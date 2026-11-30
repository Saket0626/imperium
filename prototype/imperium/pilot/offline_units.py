"""Versioned, bounded everyday unit conversion without tools or model authority."""

from dataclasses import dataclass
from decimal import Context, Decimal, Inexact, ROUND_HALF_EVEN, localcontext
import re

from .profiles import effective_profile
from .quick_replies import QuickReply, _WORD_NUMBER, _WORD_VALUES

VERSION = "vance-offline-unit-conversion-v1"
ROUTE = "offline-unit-conversion"
CLARIFY = "offline-unit-clarification"
UNSUPPORTED = "offline-unit-unsupported"
DISPLAY_SIGNIFICANT_DIGITS = 12
# These are measurement definitions, not current measured quantities.
# Reference links and derivations: docs/offline-everyday-unit-conversion.md.
HB44 = "NIST-HB44-2026-Appendix-C"
IMPERIAL = "UK-Units-of-Measurement-Regulations-1995-Schedule"
TEMP = "NIST-SP811-B9-exact-temperature-equations"
EXPLICIT_250ML = "explicit-250-milliliter-measuring-cup"


@dataclass(frozen=True)
class Unit:
    id: str
    dimension: str
    singular: str
    plural: str
    factor: Decimal | None
    source: str
    symbols: tuple[str, ...]
    names: tuple[str, ...]

    def label(self, value):
        return self.singular if value.copy_abs() == 1 else self.plural


def _unit(id_, dimension, singular, plural, factor, symbols, *names, source=HB44):
    return Unit(
        id_,
        dimension,
        singular,
        plural,
        Decimal(factor) if factor is not None else None,
        source,
        tuple(symbols.split()),
        (singular.casefold(), plural.casefold(), *names),
    )


# Factors in metres, kilograms and litres. Temperature is affine, not a
# multiplicative ratio; do not use these for temperature intervals.
UNITS = (
    _unit("mm", "length", "millimeter", "millimeters", "0.001", "mm", "millimetre", "millimetres"),
    _unit("cm", "length", "centimeter", "centimeters", "0.01", "cm", "centimetre", "centimetres"),
    _unit("m", "length", "meter", "meters", "1", "m", "metre", "metres"),
    _unit("km", "length", "kilometer", "kilometers", "1000", "km", "kilometre", "kilometres"),
    _unit("in", "length", "inch", "inches", "0.0254", "in"),
    _unit("ft", "length", "foot", "feet", "0.3048", "ft", "international foot", "international feet"),
    _unit("yd", "length", "yard", "yards", "0.9144", "yd"),
    _unit("mi", "length", "mile", "miles", "1609.344", "mi", "statute mile", "statute miles"),
    _unit("mg", "mass", "milligram", "milligrams", "0.000001", "mg"),
    _unit("g", "mass", "gram", "grams", "0.001", "g"),
    _unit("kg", "mass", "kilogram", "kilograms", "1", "kg"),
    _unit("lb", "mass", "pound", "pounds", "0.45359237", "lb lbs", "avoirdupois pound", "avoirdupois pounds"),
    _unit(
        "oz-avdp",
        "mass",
        "avoirdupois ounce",
        "avoirdupois ounces",
        "0.028349523125",
        "",
        "ounce by weight",
        "ounces by weight",
    ),
    _unit(
        "t",
        "mass",
        "metric tonne",
        "metric tonnes",
        "1000",
        "t",
        "tonne",
        "tonnes",
        "metric ton",
        "metric tons",
    ),
    _unit(
        "us-short-ton",
        "mass",
        "U.S. short ton",
        "U.S. short tons",
        "907.18474",
        "",
        "us short ton",
        "us short tons",
        "short ton",
        "short tons",
    ),
    _unit(
        "imperial-long-ton",
        "mass",
        "imperial long ton",
        "imperial long tons",
        "1016.0469088",
        "",
        "long ton",
        "long tons",
        source=IMPERIAL,
    ),
    _unit("ml", "volume", "milliliter", "milliliters", "0.001", "mL ml", "millilitre", "millilitres"),
    _unit("l", "volume", "liter", "liters", "1", "L l", "litre", "litres"),
    _unit(
        "cm3",
        "volume",
        "cubic centimeter",
        "cubic centimeters",
        "0.001",
        "cm3 cm³",
        "cubic centimetre",
        "cubic centimetres",
    ),
    _unit("m3", "volume", "cubic meter", "cubic meters", "1000", "m3 m³", "cubic metre", "cubic metres"),
    _unit(
        "us-liquid-gallon",
        "volume",
        "U.S. liquid gallon",
        "U.S. liquid gallons",
        "3.785411784",
        "",
        "us liquid gallon",
        "us liquid gallons",
        "us liquid gal",
    ),
    _unit(
        "us-liquid-quart",
        "volume",
        "U.S. liquid quart",
        "U.S. liquid quarts",
        "0.946352946",
        "",
        "us liquid quart",
        "us liquid quarts",
        "us liquid qt",
    ),
    _unit(
        "us-liquid-pint",
        "volume",
        "U.S. liquid pint",
        "U.S. liquid pints",
        "0.473176473",
        "",
        "us liquid pint",
        "us liquid pints",
        "us liquid pt",
    ),
    _unit(
        "us-fluid-ounce",
        "volume",
        "U.S. fluid ounce",
        "U.S. fluid ounces",
        "0.0295735295625",
        "",
        "us fluid ounce",
        "us fluid ounces",
        "us fl oz",
        "us fluid oz",
    ),
    _unit(
        "us-customary-cup",
        "volume",
        "U.S. customary cup",
        "U.S. customary cups",
        "0.2365882365",
        "",
        "us customary cup",
        "us customary cups",
    ),
    _unit(
        "imperial-gallon",
        "volume",
        "imperial gallon",
        "imperial gallons",
        "4.54609",
        "",
        "imperial gal",
        "uk imperial gallon",
        "uk imperial gallons",
        source=IMPERIAL,
    ),
    _unit(
        "imperial-quart",
        "volume",
        "imperial quart",
        "imperial quarts",
        "1.1365225",
        "",
        "imperial qt",
        source=IMPERIAL,
    ),
    _unit(
        "imperial-pint",
        "volume",
        "imperial pint",
        "imperial pints",
        "0.56826125",
        "",
        "imperial pt",
        source=IMPERIAL,
    ),
    _unit(
        "imperial-fluid-ounce",
        "volume",
        "imperial fluid ounce",
        "imperial fluid ounces",
        "0.0284130625",
        "",
        "imperial fl oz",
        "imperial fluid oz",
        source=IMPERIAL,
    ),
    # This alias explicitly names the cup capacity; no regional metric-cup guess.
    _unit(
        "cup-250ml",
        "volume",
        "250-milliliter measuring cup",
        "250-milliliter measuring cups",
        "0.25",
        "",
        "250 ml cup",
        "250 ml cups",
        "250 ml measuring cup",
        "250 ml measuring cups",
        "metric cup (250 ml)",
        "metric cups (250 ml)",
        source=EXPLICIT_250ML,
    ),
    _unit(
        "degC",
        "temperature",
        "degree Celsius",
        "degrees Celsius",
        None,
        "°C",
        "celsius",
        "degree c",
        "degrees c",
        source=TEMP,
    ),
    _unit(
        "degF",
        "temperature",
        "degree Fahrenheit",
        "degrees Fahrenheit",
        None,
        "°F",
        "fahrenheit",
        "degree f",
        "degrees f",
        source=TEMP,
    ),
    _unit("K", "temperature", "kelvin", "kelvins", None, "K", source=TEMP),
)

_SYMBOLS = {alias: u for u in UNITS for alias in u.symbols}
_NAMES = {alias: u for u in UNITS for alias in u.names}
_AMBIGUOUS = {
    **{
        alias: "Please specify U.S. liquid gallons or imperial gallons."
        for alias in ("gal", "gallon", "gallons", "us gallon", "us gallons", "us gal")
    },
    **{
        alias: "Please specify U.S. liquid quarts or imperial quarts."
        for alias in ("qt", "quart", "quarts", "us quart", "us quarts")
    },
    **{
        alias: "Please specify U.S. liquid pints or imperial pints."
        for alias in ("pt", "pint", "pints", "us pint", "us pints")
    },
    **{
        alias: "Please specify avoirdupois ounces for mass, or U.S. or imperial fluid ounces for volume."
        for alias in ("oz", "ounce", "ounces")
    },
    **{
        alias: "Please specify U.S. or imperial fluid ounces."
        for alias in ("fl oz", "fluid ounce", "fluid ounces")
    },
    **{
        alias: "Please specify U.S. customary cups, or a measuring cup explicitly marked 250 mL."
        for alias in ("cup", "cups", "us cup", "us cups", "metric cup", "metric cups")
    },
    **{
        alias: "Please specify metric tonnes, U.S. short tons or imperial long tons."
        for alias in ("ton", "tons", "tn")
    },
    **{
        alias: "Please specify degrees Celsius, degrees Fahrenheit, or kelvins."
        for alias in ("c", "f", "degrees", "degree", "°")
    },
    **{
        alias: "I don't assume a measuring-spoon standard. Please give an explicitly marked milliliter volume."
        for alias in (
            "tsp",
            "teaspoon",
            "teaspoons",
            "tbsp",
            "tablespoon",
            "tablespoons",
            "us teaspoon",
            "us tablespoon",
        )
    },
}

# Exact whole utterances; word numerals use the existing bounded quick-reply
# vocabulary, not a generative interpretation. Decimal literals are ASCII.
_LITERAL = r"[+-]?(?:(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"
_SPOKEN = rf"(?:(?:negative |minus )?{_WORD_NUMBER}|an?)"
_NUM = rf"(?P<num>{_LITERAL}|{_SPOKEN})"
_FORWARD = re.compile(
    rf"(?:(?:(?:can|could|would) you(?: please)? |please |i need to )?convert |what(?: is|'s) |how much is )?{_NUM}\s*(?P<src>.+?) (?:to|into|in) (?P<dst>.+)",
    re.IGNORECASE | re.ASCII,
)
_REVERSE = re.compile(
    rf"how many (?P<dst>.+?) (?:are there in|would there be in|are in|is in|in|is|are|equals?) {_NUM}\s*(?P<src>.+)",
    re.IGNORECASE | re.ASCII,
)
_CONVERT_WORD = re.compile(r"\bconvert(?:ing|ed|s)?\b", re.I | re.ASCII)
_CONVERSION_HINT = re.compile(r"\b(?:to|into|in)\b", re.I | re.ASCII)
_NUMERIC_HINT = re.compile(
    r"[0-9]|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|hundred|thousand|half|quarter)\b",
    re.I | re.ASCII,
)
_MEASURE_HINT = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join(
        re.escape(alias)
        for alias in sorted(
            (set(_NAMES) | set(_AMBIGUOUS) | set(_SYMBOLS))
            - {"in", "m", "t", "l", "g", "k", "K", "c", "f", "°"},
            key=lambda alias: (-len(alias), alias),
        )
    )
    + r")(?![a-z0-9])",
    re.I | re.ASCII,
)
_QUESTION_HINT = re.compile(r"^(?:how many |what(?: is|'s) |how much is |[+-]?[0-9])", re.I | re.ASCII)

_RESTRICTED = re.compile(
    r"\b(?:dos(?:e|es|age|ages|ing)|medic(?:ine|ines|ation|ations|al)|prescription|insulin|injection|patient|clinical|treatment|"
    r"oxygen|nitrox|trimix|scuba|div(?:e|ing)|decompression|life[- ]support|flight|spacecraft|mission|navigation|fuel|propulsion|"
    r"weapon|explosive|ammunition|ballistic|pressure|density|concentration|per|interval|difference|increase|decrease)\b",
    re.I | re.ASCII,
)


def _normalize(text):
    if (
        type(text) is not str
        or not text.strip()
        or len(text) > 240
        or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in text)
    ):
        return None
    result = text.strip().replace("’", "'").replace("−", "-")
    result = re.sub(r"\bU\.S\.?(?= |$)", "US", result, flags=re.I | re.ASCII)
    result = re.sub(r"\bU\.K\.?(?= |$)", "UK", result, flags=re.I | re.ASCII)
    result = re.sub(r" +", " ", result)
    return re.sub(r",? please$", "", result.rstrip(".?!").strip(), flags=re.I | re.ASCII)


def _resolve(label):
    label = label.strip()
    # SI symbols remain case sensitive: Mm is not mm; ML is not mL.
    return _SYMBOLS.get(label) or _NAMES.get(label.casefold())


def _ambiguous(label):
    return _AMBIGUOUS.get(label.strip().casefold())


def _numeric(string):
    if re.fullmatch(_LITERAL, string, re.ASCII):
        return Decimal(string), string
    normalized = string.casefold()
    if normalized in {"a", "an"}:
        return Decimal(1), "1"
    negative = normalized.startswith(("negative ", "minus "))
    normalized = normalized.removeprefix("negative ").removeprefix("minus ")
    amount = sum(_WORD_VALUES[word] for word in normalized.replace("-", " ").split())
    v = Decimal(-amount if negative else amount)
    return v, str(v)


def _temperature(value, source, target):
    if value < {"degC": Decimal("-273.15"), "degF": Decimal("-459.67"), "K": Decimal("0")}[source.id]:
        raise ValueError("below-absolute-zero")
    if source.id == target.id:
        return value
    if source.id == "degF":
        return (
            (value - Decimal("32")) / Decimal("1.8")
            if target.id == "degC"
            else (value + Decimal("459.67")) / Decimal("1.8")
        )
    c = value if source.id == "degC" else value - Decimal("273.15")
    return (
        c
        if target.id == "degC"
        else c + Decimal("273.15")
        if target.id == "K"
        else c * Decimal("1.8") + Decimal("32")
    )


def _format(value):
    if not value:
        return "0"
    result = format(value, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def _convert(value, source, target):
    with localcontext(Context(prec=96, rounding=ROUND_HALF_EVEN)) as ctx:
        if source.dimension == "temperature":
            result = _temperature(value, source, target)
        else:
            if value < 0:
                raise ValueError("negative-quantity")
            result = value if source.id == target.id else value * source.factor / target.factor
        inexact = ctx.flags[Inexact]
        # A bounded nonzero result stays nonzero: preserve significant, rather
        # than fixed decimal, digits across small and large everyday quantities.
        rounded = (
            result.quantize(Decimal(1).scaleb(result.adjusted() - DISPLAY_SIGNIFICANT_DIGITS + 1))
            if result
            else result
        )
        return rounded, bool(inexact or rounded != result)


def _source_record(source, target, approximate):
    return {
        "kind": ROUTE,
        "version": VERSION,
        "dimension": source.dimension,
        "source_unit": source.id,
        "target_unit": target.id,
        "source_definition": source.source,
        "target_definition": target.source,
        "source_factor": None if source.factor is None else str(source.factor),
        "target_factor": None if target.factor is None else str(target.factor),
        "equation": "affine-temperature"
        if source.dimension == "temperature"
        else "multiply-source-divide-target",
        "approximate_display": approximate,
        "display_significant_digits": DISPLAY_SIGNIFICANT_DIGITS,
    }


def _unsupported():
    return QuickReply(
        "I can convert one ordinary quantity between supported length, mass, absolute temperature or volume units. "
        "I won't infer compound, medical, operational, currency or cross-dimension calculations here.",
        UNSUPPORTED,
    )


def _explicit_conversion(text):
    return bool(_CONVERT_WORD.search(text) and (_NUMERIC_HINT.search(text) or _MEASURE_HINT.search(text)))


def _malformed_conversion(text):
    return _explicit_conversion(text) or bool(
        _QUESTION_HINT.search(text)
        and _NUMERIC_HINT.search(text)
        and _MEASURE_HINT.search(text)
        and (_CONVERSION_HINT.search(text) or text.lower().startswith("how many "))
    )


def answer(text, preferences, *, channel="voice"):
    """None for non-conversion chatter; unsupported/clarify never invent values."""
    normalized = _normalize(text)
    # Explicit attempted conversions with malformed/control/long input fail
    # without substring arithmetic or passing an apparent conversion to a model.
    if normalized is None:
        return _unsupported() if type(text) is str and _malformed_conversion(text[:240]) else None
    explicit = _explicit_conversion(normalized)
    match = _REVERSE.fullmatch(normalized) or _FORWARD.fullmatch(normalized)
    if not match:
        return _unsupported() if _malformed_conversion(normalized) else None
    source_label, dest_label = match["src"].strip(), match["dst"].strip()
    source, target = _resolve(source_label), _resolve(dest_label)
    ambiguous_source, ambiguous_target = _ambiguous(source_label), _ambiguous(dest_label)
    ambiguous = ambiguous_source or ambiguous_target
    if not (explicit or source or target or ambiguous):
        return None
    if _RESTRICTED.search(normalized):
        return _unsupported()
    if (source is None and ambiguous_source is None) or (target is None and ambiguous_target is None):
        return _unsupported()
    if ambiguous:
        return QuickReply(ambiguous, CLARIFY)
    if source.dimension != target.dimension:
        return QuickReply(
            "Those units measure different kinds of quantities. I can't convert them directly.", CLARIFY
        )
    value, literal = _numeric(match["num"])
    try:
        converted, approximate = _convert(value, source, target)
    except ValueError as error:
        explanation = (
            "That absolute temperature is below absolute zero."
            if str(error) == "below-absolute-zero"
            else "I only support nonnegative length, mass and volume quantities here."
        )
        return QuickReply(explanation, CLARIFY)
    left = f"{literal} {source.label(value)}"
    right = f"{_format(converted)} {target.label(converted)}"
    profile = effective_profile(preferences, channel)
    if approximate:
        reply = {
            "friend": f"{left} is about {right}.",
            "butler": f"{left} converts to approximately {right}.",
            "robotic": f"{left} is approximately {right}.",
        }[profile]
    else:
        reply = {
            "friend": f"{left} is {right}.",
            "butler": f"{left} converts to {right}.",
            "robotic": f"{left} equals {right}.",
        }[profile]
    if source.dimension == "temperature":
        reply = "For absolute temperature, " + reply
    return QuickReply(reply, ROUTE, (_source_record(source, target, approximate),))


def record_timing(timings, reply):
    if timings is not None:
        timings.update(reply_route=f"{VERSION}:{reply.route}", fact_sources=list(reply.sources))
