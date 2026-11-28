"""Closed owner literal parser for public NWS forecast admission.

A match is only a proposed exact location, never permission to transmit it.
"""

import re

from .contracts import ProviderError
from .nws_public_provider import (
    FORECAST_GET,
    PublicForecastAdmission,
    _POINT,
    _validated_evidence,
    canonical_arguments,
)

_LITERAL = re.compile(
    r"(?i:(?:read|check|show)\s+(?:the\s+)?nws\s+forecast\s+for\s+public\s+coordinates\s+)"
    + rf"({_POINT})\s*,\s*({_POINT})\s+(?i:for\s+)([1-4])\s+(?i:periods?)\.?",
    re.ASCII,
)
_MASK = re.compile(r"(?i:\bpublic\s+coordinates\s+)" + rf"{_POINT}\s*,\s*{_POINT}(?![0-9.])", re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 240 or operation != FORECAST_GET:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(
            operation, {"latitude": match[1], "longitude": match[2], "periods": int(match[3])}
        )
    except ProviderError:
        return None


def mask_literals(text):
    return _MASK.sub("public coordinates [withheld]", text) if type(text) is str else ""


def matches_admitted(admission, args):
    try:
        return type(admission) is PublicForecastAdmission and admission.args == canonical_arguments(
            FORECAST_GET, args
        )
    except ProviderError:
        return False


def receipt_matches(admission, args, evidence):
    if not matches_admitted(admission, args):
        return False
    try:
        checked = _validated_evidence(FORECAST_GET, args, evidence)
        return (
            checked.data["review_id"] == admission.review_id
            and checked.data["scope"] == admission.scope
            and checked.data["generation"] == admission.generation
        )
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    return "Provide exact public landmark coordinates and how many forecast periods (1 to 4). I won't infer your location. A separate local review is needed to transmit coordinates."


CLARIFY = details_reply(FORECAST_GET)
NOT_ADMITTED = "The exact public coordinates have not been reviewed for this forecast."
