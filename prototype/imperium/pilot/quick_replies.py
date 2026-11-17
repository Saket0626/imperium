"""Small exact local answers with no tools or execution authority.

Only whole utterances match. Mixed work, ambiguous math and other timezones fall
through to the shared reasoning/approval path. No source content is interpreted.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
import re
from zoneinfo import ZoneInfo

from .profiles import effective_profile


VERSION = "vance-quick-replies-v1"
_NUMBER = r"-?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?"
_MATH = re.compile(
    rf"(?:(?:what is|what's|calculate)\s+)?({_NUMBER})\s*"
    rf"(\+|-|\*|/|×|÷|plus|minus|times|multiplied by|divided by)\s*({_NUMBER})",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class QuickReply:
    text: str
    route: str
    sources: tuple[dict, ...] = ()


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


def answer(text, preferences, *, channel, now, timezone_name):
    if type(text) is not str or not 1 <= len(text) <= 160:
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        return None
    normalized = text.strip().lower().rstrip(".!?").strip()
    profile = effective_profile(preferences, channel)
    if re.fullmatch(r"(?:hello|hi|hey)(?:,? vance)?", normalized):
        return QuickReply(
            {
                "butler": "Good day. How may I help?",
                "robotic": "Hello. How can I help?",
                "friend": "Hi. What's on your mind?",
            }[profile],
            "greeting",
        )
    if re.fullmatch(r"(?:thank you|thanks)(?:,? vance)?", normalized):
        return QuickReply(
            {"butler": "You're welcome.", "robotic": "You're welcome.", "friend": "Anytime."}[profile],
            "thanks",
        )
    if normalized in {"who are you", "what is your name", "what's your name"}:
        return QuickReply(
            {
                "butler": "I am VANCE, your personal assistant.",
                "robotic": "I'm VANCE, your personal assistant.",
                "friend": "I'm VANCE, your personal assistant.",
            }[profile],
            "identity",
        )
    if normalized in {"what time is it", "what time is it now", "what's the time", "what is the time"}:
        local = datetime.fromtimestamp(now, ZoneInfo(timezone_name))
        stamp = f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"
        abbreviation = local.tzname()
        zone = {
            "America/Chicago": "Central Daylight Time" if local.dst() else "Central Standard Time",
            "America/New_York": "Eastern Daylight Time" if local.dst() else "Eastern Standard Time",
            "America/Denver": "Mountain Daylight Time" if local.dst() else "Mountain Standard Time",
            "America/Los_Angeles": "Pacific Daylight Time" if local.dst() else "Pacific Standard Time",
            "UTC": "UTC",
        }.get(timezone_name, f"{abbreviation} ({timezone_name})")
        text = {
            "butler": f"The time is {stamp} {zone}.",
            "robotic": f"It's {stamp} {zone}.",
            "friend": f"It's {stamp} {zone}.",
        }[profile]
        source = {
            "kind": "host-clock",
            "timezone": timezone_name,
            "captured_at": datetime.fromtimestamp(now, timezone.utc).isoformat(),
            "local_at": local.isoformat(),
        }
        return QuickReply(text, "local-time", (source,))
    match = _MATH.fullmatch(normalized)
    if match is None:
        return None
    left, operation, right = match.groups()
    # Bare dates/ranges such as 1/2 or 11-17 need interpretation in context.
    explicit = normalized.startswith(("what is ", "what's ", "calculate "))
    if operation in {"/", "-"} and not explicit and f" {operation} " not in normalized:
        return None
    a, b = Fraction(left), Fraction(right)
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
    return QuickReply(f"{_number(a)} {symbol} {_number(b)} = {_number(result)}.", "arithmetic")


def record_timing(timings, reply):
    if timings is not None:
        timings.update(reply_route=f"{VERSION}:{reply.route}", fact_sources=list(reply.sources))
