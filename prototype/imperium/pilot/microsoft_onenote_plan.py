"""Exact confirmed owner literals only for independent OneNote metadata."""

import re
from .contracts import ProviderError
from .microsoft_onenote_provider import (
    NOTEBOOK_GET,
    SECTION_GET,
    PAGES_LIST,
    NAMESPACE,
    SCOPES,
    OneNoteGrant,
    canonical_arguments,
    _admitted,
    _receipt_counts,
    _ID_PATTERN,
)

_LITERAL = rf"(?:\"({_ID_PATTERN})\"|({_ID_PATTERN}))"
_PREFIX = r"(?i:(?:read|check|show)\s+(?:my\s+)?(?:microsoft\s+)?onenote\s+"
_RE = {
    NOTEBOOK_GET: re.compile(
        _PREFIX + r"notebook\s+metadata\s+for\s+notebook\s+id\s+)" + _LITERAL + r"\.?", re.ASCII
    ),
    SECTION_GET: re.compile(
        _PREFIX
        + r"section\s+metadata\s+for\s+notebook\s+id\s+)"
        + _LITERAL
        + r"(?i:\s+section\s+id\s+)"
        + _LITERAL
        + r"\.?",
        re.ASCII,
    ),
    PAGES_LIST: re.compile(
        _PREFIX
        + r"(?:pages|page\s+metadata)\s+from\s+notebook\s+id\s+)"
        + _LITERAL
        + r"(?i:\s+section\s+id\s+)"
        + _LITERAL
        + r"(?:(?i:\s+limit\s+)([0-9]{1,2}))?\.?",
        re.ASCII,
    ),
}
_MASK = re.compile(
    r"(?i:\b(?:notebook|section)\s+id\s+)(?:\""
    + _ID_PATTERN
    + r"\"|"
    + _ID_PATTERN
    + r")(?![A-Za-z0-9_!:/%=-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1400 or type(operation) is not str or operation not in _RE:
        return None
    match = _RE[operation].fullmatch(text.strip())
    if match is None:
        return None
    args = {"notebook_id": match[1] or match[2]}
    if operation != NOTEBOOK_GET:
        args["section_id"] = match[3] or match[4]
    if operation == PAGES_LIST and match[5] is not None:
        args["max_results"] = int(match[5])
    try:
        return canonical_arguments(operation, args)
    except (ProviderError, ValueError):
        return None


def mask_literals(text):
    return _MASK.sub("OneNote ID ", text) if type(text) is str else ""


def _operation(args):
    if type(args) is dict and set(args) == {"notebook_id"}:
        return NOTEBOOK_GET
    if type(args) is dict and set(args) == {"notebook_id", "section_id"}:
        return SECTION_GET
    return PAGES_LIST


def matches_admitted(grant, args):
    try:
        return (
            type(grant) is OneNoteGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and _admitted(grant, canonical_arguments(_operation(args), args))
        )
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError):
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        if not (
            data.get("account_id") == grant.account_id
            and data.get("microsoft_subject") == grant.subject
            and data.get("microsoft_tenant_id") == grant.tenant_id
            and data.get("connection_revision") == grant.revision
            and data.get("admission_epoch") == grant.account_epoch
            and data.get("account_epoch") == grant.account_epoch
        ):
            return False
        _receipt_counts(_operation(args), args, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    if operation == NOTEBOOK_GET:
        return "Please confirm one exact admitted OneNote notebook ID for metadata."
    if operation == SECTION_GET:
        return "Please confirm the exact admitted OneNote notebook and section IDs for metadata."
    return "Please confirm the exact admitted OneNote notebook and section IDs, optionally with a limit of 1 to 25 page metadata records."


CLARIFY = "Would you like metadata for an exact admitted OneNote notebook, section, or one bounded first page of its page titles?"
NOT_ADMITTED = (
    "That notebook or section is not available under your separate saved OneNote read authorization."
)
