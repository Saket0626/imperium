"""Exact confirmed owner literals, never inferred Trello board/card authority."""

import re
from .contracts import ProviderError
from .trello_provider import (
    BOARD_GET,
    CARD_GET,
    NAMESPACE,
    SCOPES,
    TrelloGrant,
    canonical_arguments,
    admitted_targets,
    _admitted,
    _receipt_counts,
    _ID_PATTERN,
)

_LITERAL = rf"(?:\"({_ID_PATTERN})\"|({_ID_PATTERN}))"
_PREFIX = r"(?i:(?:read|check|show)\s+(?:my\s+)?trello\s+"
_RE = {
    BOARD_GET: re.compile(_PREFIX + r"board\s+metadata\s+for\s+board\s+id\s+)" + _LITERAL + r"\.?", re.ASCII),
    CARD_GET: re.compile(
        _PREFIX
        + r"card\s+metadata\s+for\s+board\s+id\s+)"
        + _LITERAL
        + r"(?i:\s+card\s+id\s+)"
        + _LITERAL
        + r"\.?",
        re.ASCII,
    ),
}
_MASK = re.compile(
    r"(?i:\b(?:board|card)\s+id\s+)(?:\""
    + _ID_PATTERN
    + r"\"|"
    + _ID_PATTERN
    + r")(?![A-Za-z0-9_!:/%=-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or type(operation) is not str or operation not in _RE:
        return None
    match = _RE[operation].fullmatch(text.strip())
    if match is None:
        return None
    args = {"board_id": match[1] or match[2]}
    if operation == CARD_GET:
        args["card_id"] = match[3] or match[4]
    try:
        return canonical_arguments(operation, args)
    except (ProviderError, ValueError):
        return None


def mask_literals(text):
    return _MASK.sub("Trello ID ", text) if type(text) is str else ""


def _operation(args):
    return BOARD_GET if type(args) is dict and set(args) == {"board_id"} else CARD_GET


def matches_admitted(grant, args):
    try:
        return (
            type(grant) is TrelloGrant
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
        operation = _operation(args)
        if not (
            data.get("account_id") == grant.account_id
            and data.get("trello_subject") == grant.subject
            and data.get("workspace_id") == grant.workspace_id
            and data.get("connection_revision") == grant.revision
            and data.get("admission_epoch") == grant.account_epoch
            and data.get("account_epoch") == grant.account_epoch
        ):
            return False
        if (
            operation == CARD_GET
            and data.get("list_id") != admitted_targets(grant.boards, grant.cards)[1][args["card_id"]].list_id
        ):
            return False
        _receipt_counts(operation, args, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    if operation == BOARD_GET:
        return "Please confirm one exact admitted Trello board ID for metadata."
    return "Please confirm the exact admitted Trello board and card IDs for card metadata."


CLARIFY = "Would you like metadata for an exact admitted Trello board or an exact admitted regular card?"
NOT_ADMITTED = "That board or card is not available under your separate saved Trello read authorization."
