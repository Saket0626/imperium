"""Exact public DOI proposal and RAM-admission receipt matching."""

import re

from .contracts import ProviderError
from .crossref_public_provider import DOI_GET, PublicDoiAdmission, _validated_evidence, canonical_arguments


_LITERAL = re.compile(
    r'(?i:(?:read|show|check) Crossref metadata for DOI) "([A-Za-z0-9._;()/\-]+)"\.?', re.ASCII
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 260 or operation != DOI_GET:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(operation, {"doi": match[1]})
    except ProviderError:
        return None


def matches_admitted(admission, args):
    try:
        return type(admission) is PublicDoiAdmission and admission.args == canonical_arguments(DOI_GET, args)
    except ProviderError:
        return False


def receipt_matches(admission, args, evidence):
    try:
        if not matches_admitted(admission, args):
            return False
        checked = _validated_evidence(DOI_GET, args, evidence)
        return (checked.data["review_id"], checked.data["scope"], checked.data["generation"]) == (
            admission.review_id,
            admission.scope,
            admission.generation,
        )
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
        return False


CLARIFY = "Enter the exact public DOI (not a link or title). A separate owner review is required before sending it to Crossref."
NOT_ADMITTED = "The exact public DOI has not been reviewed for this metadata read."
