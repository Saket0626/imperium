"""Exact public Wikipedia article-title proposal and RAM receipt matching."""

import re

from .contracts import ProviderError
from .wikipedia_public_provider import (
    ARTICLE_GET,
    PublicArticleAdmission,
    _validated_evidence,
    canonical_arguments,
)


_LITERAL = re.compile(r'(?i:(?:read|show|check) English Wikipedia introduction for title) "([^"\r\n]+)"\.?')


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 270 or operation != ARTICLE_GET:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(operation, {"title": match[1]})
    except ProviderError:
        return None


def matches_admitted(admission, args):
    try:
        return type(admission) is PublicArticleAdmission and admission.args == canonical_arguments(
            ARTICLE_GET, args
        )
    except ProviderError:
        return False


def receipt_matches(admission, args, evidence):
    try:
        if not matches_admitted(admission, args):
            return False
        checked = _validated_evidence(ARTICLE_GET, args, evidence)
        return (checked.data["review_id"], checked.data["scope"], checked.data["generation"]) == (
            admission.review_id,
            admission.scope,
            admission.generation,
        )
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
        return False


CLARIFY = "Enter the exact public English Wikipedia article title (not a link or search). A separate review is required before sending it."
NOT_ADMITTED = "The exact public article title has not been reviewed for this read."
