"""Exact public ISBN proposal and RAM-admission receipt matching."""

import re

from .contracts import ProviderError
from .openlibrary_public_provider import (
    ISBN_GET,
    PublicIsbnAdmission,
    _validated_evidence,
    canonical_arguments,
)


_LITERAL = re.compile(
    r'(?i:(?:read|show|check) Open Library metadata for ISBN) "([0-9Xx -]{1,25})"\.?', re.ASCII
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 100 or operation != ISBN_GET:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(operation, {"isbn": match[1]})
    except ProviderError:
        return None


def matches_admitted(admission, args):
    try:
        return type(admission) is PublicIsbnAdmission and admission.args == canonical_arguments(
            ISBN_GET, args
        )
    except ProviderError:
        return False


def receipt_matches(admission, args, evidence):
    try:
        if not matches_admitted(admission, args):
            return False
        checked = _validated_evidence(ISBN_GET, args, evidence)
        return (checked.data["review_id"], checked.data["scope"], checked.data["generation"]) == (
            admission.review_id,
            admission.scope,
            admission.generation,
        )
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
        return False


CLARIFY = "Enter a checksum-valid bare or hyphenated ISBN-10 or ISBN-13 (not a link or title). A separate owner review is required before sending it to Open Library."
NOT_ADMITTED = "The exact public ISBN has not been reviewed for this metadata read."
