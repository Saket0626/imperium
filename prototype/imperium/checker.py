"""Closed scalar profile scalar-ascii-v1.

Library numeric constructors are not the admission grammar. A valid profile
parse is equivalent or supported-but-wrong against the supplied gold pair.
Words, units, and non-ASCII text stay unsupported-undecided.
"""

from __future__ import annotations

import math
import re

BYTE_CAP = 40
DIGIT_CAP = 16
_GOLD_ABS_LIMIT = 10**DIGIT_CAP
_NONFINITE = re.compile(r"[+-]?(?:nan|inf|infinity)\Z", re.IGNORECASE)
_EXPONENT = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)[eE][+-]?[0-9]*\Z")
_FRACTION = re.compile(r"[+-]?[0-9]+/[0-9]+\Z")
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+\.[0-9]*|\.[0-9]+)\Z")
_INTEGER = re.compile(r"[+-]?[0-9]+\Z")


def check_scalar(raw: str, gold_num: int = 1, gold_den: int = 2) -> dict:
    gold = _reference(gold_num, gold_den)
    if gold is None:
        return _result("invalid-reference", "invalid-gold", None)
    if not isinstance(raw, str):
        return _result("invalid-for-profile", "not-text", None)
    if len(raw) > BYTE_CAP:
        return _result("invalid-for-profile", "overlong", None)
    try:
        encoded = raw.encode("utf-8")
    except UnicodeEncodeError:
        return _result("invalid-for-profile", "invalid-encoding", None)
    if len(encoded) > BYTE_CAP:
        return _result("invalid-for-profile", "overlong", None)
    if any(ord(ch) > 127 for ch in raw):
        return _result("unsupported-undecided", "non-ascii", None)
    if raw == "":
        return _result("invalid-for-profile", "empty", None)
    if _NONFINITE.fullmatch(raw):
        return _result("invalid-for-profile", "nonfinite", None)

    letters = any(ch.isalpha() for ch in raw)
    if letters:
        if _EXPONENT.fullmatch(raw):
            return _result("invalid-for-profile", "exponent", None)
        if any(ch.isdigit() or ch in "./" for ch in raw):
            return _result("unsupported-undecided", "unit", None)
        return _result("unsupported-undecided", "word", None)

    if "_" in raw:
        return _result("invalid-for-profile", "underscore", None)
    if any(ch.isspace() for ch in raw):
        return _result("invalid-for-profile", "whitespace", None)

    parsed = _parse(raw)
    if isinstance(parsed, str):
        return _result("invalid-for-profile", parsed, None)
    num, den = parsed
    if (num, den) == gold:
        return _result("equivalent", "exact-match", (num, den))
    return _result("supported-but-wrong", "gold-mismatch", (num, den))


def _reference(gold_num: object, gold_den: object) -> tuple[int, int] | None:
    if not _plain_int(gold_num) or not _plain_int(gold_den):
        return None
    if gold_den == 0 or abs(gold_num) >= _GOLD_ABS_LIMIT or abs(gold_den) >= _GOLD_ABS_LIMIT:
        return None
    return _reduce(gold_num, gold_den)


def _parse(raw: str) -> tuple[int, int] | str:
    if _FRACTION.fullmatch(raw):
        sign, body = _split_sign(raw)
        numer_text, den_text = body.split("/", 1)
        if len(numer_text) > DIGIT_CAP or len(den_text) > DIGIT_CAP:
            return "overlong"
        den = int(den_text)
        if den == 0:
            return "zero-denominator"
        return _reduce(sign * int(numer_text), den)
    if _DECIMAL.fullmatch(raw):
        sign, body = _split_sign(raw)
        left, right = body.split(".", 1)
        if left == "" and right == "":
            return "lone-dot"
        if len(left) + len(right) > DIGIT_CAP:
            return "overlong"
        numer = int((left or "0") + (right or ""))
        return _reduce(sign * numer, 10 ** len(right) if right else 1)
    if _INTEGER.fullmatch(raw):
        sign, body = _split_sign(raw)
        if len(body) > DIGIT_CAP:
            return "overlong"
        return _reduce(sign * int(body), 1)
    if raw in {".", "+.", "-."}:
        return "lone-dot"
    if raw.count("/") == 1:
        _left, right = raw.split("/", 1)
        if right[:1] in "+-":
            return "second-sign"
        return "expression"
    if raw[:1] in "+-" and any(ch in "+-" for ch in raw[1:]):
        return "second-sign"
    if any(ch in "+-*/()" for ch in raw):
        return "expression"
    return "malformed"


def _split_sign(raw: str) -> tuple[int, str]:
    if raw[0] == "+":
        return 1, raw[1:]
    if raw[0] == "-":
        return -1, raw[1:]
    return 1, raw


def _reduce(numer: int, den: int) -> tuple[int, int]:
    if den < 0:
        numer, den = -numer, -den
    factor = math.gcd(numer, den)
    return numer // factor, den // factor


def _plain_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _result(status: str, reason: str, pair: tuple[int, int] | None) -> dict:
    return {"status": status, "reason": reason, "pair": pair}
