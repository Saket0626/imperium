"""Exact public Learn proposal and RAM-admission receipt matching."""

import re

from .contracts import ProviderError
from .learn_public_provider import (
    SEARCH,
    PublicLearnAdmission,
    _validated_evidence,
    canonical_arguments,
)


_LITERAL = re.compile(r'(?i:(?:search|find) Microsoft Learn public docs for) "([^"\r\n]+)"\.?', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 320 or operation != SEARCH:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(operation, {"query": match[1]})
    except ProviderError:
        return None


def matches_admitted(admission, args):
    try:
        return type(admission) is PublicLearnAdmission and admission.args == canonical_arguments(SEARCH, args)
    except ProviderError:
        return False


def receipt_matches(admission, args, evidence):
    try:
        if not matches_admitted(admission, args):
            return False
        checked = _validated_evidence(SEARCH, args, evidence)
        return (checked.data["review_id"], checked.data["scope"], checked.data["generation"]) == (
            admission.review_id,
            admission.scope,
            admission.generation,
        )
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
        return False


CLARIFY = "Enter a bounded public technical question without personal data or credentials. A separate owner review is required."
NOT_ADMITTED = "The exact public question has not been reviewed."
