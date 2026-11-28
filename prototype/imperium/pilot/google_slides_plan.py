"""Closed owner literal selection and current exact Slides receipt bindings."""

import re
from .contracts import ProviderError
from .google_slides_provider import (
    PRESENTATION_GET,
    PAGE_READ,
    NAMESPACE,
    SCOPES,
    GoogleSlidesGrant,
    admitted_presentations,
    canonical_arguments,
    receipt_counts,
)

_PRESENTATION = r"[A-Za-z0-9_-]{1,256}"
_PAGE = r"[A-Za-z0-9_][A-Za-z0-9_:-]{4,127}"
_PRESENTATION_LITERAL = r'(?:(?:"(' + _PRESENTATION + r')")|(' + _PRESENTATION + r"))"
_PAGE_LITERAL = r'(?:(?:"(' + _PAGE + r')")|(' + _PAGE + r"))"
_META = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?google\s+slides\s+(?:presentation\s+)?metadata\s+for\s+presentation\s+id\s+)"
    + _PRESENTATION_LITERAL
    + r"\.?",
    re.ASCII,
)
_READ = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?google\s+slides\s+(?:slide\s+)?text\s+(?:from|for)\s+presentation\s+id\s+)"
    + _PRESENTATION_LITERAL
    + r"(?i:\s+(?:page|slide)\s+id\s+)"
    + _PAGE_LITERAL
    + r"\.?",
    re.ASCII,
)
_MASK_PRESENTATION = re.compile(
    r"(?i:\bpresentation\s+id\s+)(?:\"" + _PRESENTATION + r"\"|" + _PRESENTATION + r")(?![A-Za-z0-9_-])",
    re.ASCII,
)
_MASK_PAGE = re.compile(
    r"(?i:\b(?:page|slide)\s+id\s+)(?:\"" + _PAGE + r"\"|" + _PAGE + r")(?![A-Za-z0-9_:-])", re.ASCII
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or type(operation) is not str:
        return None
    try:
        value = text.strip()
        if operation == PRESENTATION_GET and (match := _META.fullmatch(value)) is not None:
            return canonical_arguments(operation, {"presentation_id": match[1] or match[2]})
        if operation == PAGE_READ and (match := _READ.fullmatch(value)) is not None:
            return canonical_arguments(
                operation, {"presentation_id": match[1] or match[2], "page_id": match[3] or match[4]}
            )
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    if type(text) is not str:
        return ""
    return _MASK_PAGE.sub("page ID ", _MASK_PRESENTATION.sub("presentation ID ", text))


def _operation(args):
    return PRESENTATION_GET if type(args) is dict and set(args) == {"presentation_id"} else PAGE_READ


def matches_admitted(grant, args):
    try:
        canonical = canonical_arguments(_operation(args), args)
        if (
            type(grant) is not GoogleSlidesGrant
            or grant.namespace != NAMESPACE
            or type(grant.scopes) is not frozenset
            or grant.scopes != SCOPES
        ):
            return False
        selected, page = canonical["presentation_id"], canonical.get("page_id")
        admitted = admitted_presentations(grant.presentations)
        return selected in admitted and (page is None or page in admitted[selected])
    except (ProviderError, ValueError, TypeError):
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        operation = _operation(args)
        selected = canonical_arguments(operation, args)
        if not (
            data.get("presentation_id") == selected["presentation_id"]
            and data.get("page_id") == selected.get("page_id")
            and data.get("account_id") == grant.account_id
            and data.get("google_subject") == grant.subject
            and data.get("grant_namespace") == NAMESPACE
            and type(data.get("connection_revision")) is int
            and data["connection_revision"] == grant.revision
            and type(data.get("admission_epoch")) is int
            and data["admission_epoch"] == grant.account_epoch
            and type(data.get("account_epoch")) is int
            and data["account_epoch"] == grant.account_epoch
        ):
            return False
        receipt_counts(operation, selected, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, UnicodeError):
        return False


def details_reply(operation):
    if operation == PRESENTATION_GET:
        return "Please confirm one exact admitted Google Slides presentation ID."
    return "Please confirm both the exact Google Slides presentation ID and exact admitted page ID. I can read direct shape text from one page only."


CLARIFY = "Would you like metadata for one exact Google Slides presentation, or bounded direct text from one exact admitted slide page?"
NOT_ADMITTED = (
    "That presentation or page isn't available under your separate saved Google Slides read authorization."
)
