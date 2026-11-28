"""Exact owner-literal proof for independently admitted Google Tasks list reads."""

import re

from .contracts import ProviderError
from .google_tasks_provider import (
    METADATA,
    TASKS_LIST,
    NAMESPACE,
    SCOPES,
    GoogleTasksGrant,
    admitted_ids,
    canonical_arguments,
    _receipt_counts,
)


_ID = r"[A-Za-z0-9_-]{1,254}={0,2}"
_LITERAL = rf'(?:"({_ID})"|({_ID}))'
_META = re.compile(
    r"(?i:(?:read|show|check)\s+(?:my\s+)?google\s+tasks\s+(?:(?:task\s+)?list\s+)?metadata\s+for\s+(?:task\s*)?list\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_LIST = re.compile(
    r"(?i:(?:read|show|check)\s+(?:my\s+)?google\s+tasks\s+(?:tasks\s+)?from\s+(?:task\s*)?list\s+id\s+)"
    + _LITERAL
    + r"(?:(?i:\s+limit\s+)([0-9]{1,2}))?\.?",
    re.ASCII,
)
_COUNT_FIRST = re.compile(
    r"(?i:(?:read|show|check)\s+(?:the\s+)?)([0-9]{1,2})(?i:\s+tasks\s+from\s+(?:my\s+)?google\s+tasks\s+(?:task\s*)?list\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_MASK = re.compile(
    r"(?i:\b(?:task\s*)?list\s+id\s+)(?:\"" + _ID + r"\"|" + _ID + r")(?![A-Za-z0-9_+/=:%-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1000 or type(operation) is not str:
        return None
    text = text.strip()
    try:
        if operation == METADATA and (match := _META.fullmatch(text)) is not None:
            return canonical_arguments(operation, {"tasklist_id": match[1] or match[2]})
        if operation == TASKS_LIST:
            if (match := _LIST.fullmatch(text)) is not None:
                args = {"tasklist_id": match[1] or match[2]}
                if match[3] is not None:
                    args["max_results"] = int(match[3])
                return canonical_arguments(operation, args)
            if (match := _COUNT_FIRST.fullmatch(text)) is not None:
                return canonical_arguments(
                    operation, {"tasklist_id": match[2] or match[3], "max_results": int(match[1])}
                )
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _MASK.sub("list ID ", text) if type(text) is str else ""


def _operation(args):
    return METADATA if type(args) is dict and set(args) == {"tasklist_id"} else TASKS_LIST


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(_operation(args), args)["tasklist_id"]
        return (
            type(grant) is GoogleTasksGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected in admitted_ids(grant.tasklist_ids)
        )
    except ProviderError:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        operation = _operation(args)
        selected = canonical_arguments(operation, args)
        if not (
            data.get("tasklist_id") == selected["tasklist_id"]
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
        _receipt_counts(operation, selected, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    if operation == METADATA:
        return "Please confirm one exact admitted Google Tasks list ID for its metadata."
    return (
        "Please confirm one exact admitted Google Tasks list ID, optionally with a limit from 1 to 20 tasks."
    )


CLARIFY = "Would you like the metadata or one bounded task page from an exact admitted Google Tasks list ID?"
NOT_ADMITTED = "That list isn't available under your separate saved Google Tasks read authorization."
