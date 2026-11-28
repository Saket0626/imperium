"""Closed exact Dropbox literal selection and current receipt bindings."""

import re
from dataclasses import asdict
from .contracts import ProviderError
from .dropbox_provider import (
    METADATA_GET,
    FOLDER_LIST,
    NAMESPACE,
    SCOPES,
    DropboxGrant,
    admitted_items,
    root_binding,
    canonical_arguments,
    receipt_counts,
)

_ID = r"id:[A-Za-z0-9_-]{6,256}"
_LITERAL = r'(?:"(' + _ID + r')"|(' + _ID + r"))"
_META = re.compile(
    r"(?i:(?:read|show|check)\s+(?:my\s+)?dropbox\s+(?:item\s+)?metadata\s+for\s+item\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_LIST = re.compile(
    r"(?i:(?:list|read|show|check)\s+(?:my\s+)?dropbox\s+(?:(?:folder\s+contents|folder\s+entries)\s+(?:for|from|in)\s+)?folder\s+id\s+)"
    + _LITERAL
    + r"(?:(?i:\s+limit\s+)([0-9]{1,2}))?\.?",
    re.ASCII,
)
_COUNT = re.compile(
    r"(?i:(?:list|read|show)\s+(?:the\s+)?)([0-9]{1,2})(?i:\s+dropbox\s+(?:items|entries)\s+from\s+folder\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_MASK = re.compile(_ID, re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or type(operation) is not str:
        return None
    try:
        value = text.strip()
        if operation == METADATA_GET and (match := _META.fullmatch(value)) is not None:
            return canonical_arguments(operation, {"item_id": match[1] or match[2]})
        if operation == FOLDER_LIST:
            if (match := _LIST.fullmatch(value)) is not None:
                args = {"folder_id": match[1] or match[2]}
                if match[3] is not None:
                    args["max_results"] = int(match[3])
                return canonical_arguments(operation, args)
            if (match := _COUNT.fullmatch(value)) is not None:
                return canonical_arguments(
                    operation, {"folder_id": match[2] or match[3], "max_results": int(match[1])}
                )
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _MASK.sub(" ", text) if type(text) is str else ""


def _operation(args):
    return METADATA_GET if type(args) is dict and set(args) == {"item_id"} else FOLDER_LIST


def matches_admitted(grant, args):
    try:
        operation = _operation(args)
        canonical = canonical_arguments(operation, args)
        selected = canonical["folder_id" if operation == FOLDER_LIST else "item_id"]
        if not (
            type(grant) is DropboxGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
        ):
            return False
        root_binding(grant.root)
        items = admitted_items(grant.items)
        return selected in items and (operation != FOLDER_LIST or items[selected] == "folder")
    except (ProviderError, ValueError, TypeError):
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        operation = _operation(args)
        selected_args = canonical_arguments(operation, args)
        selected = selected_args["folder_id" if operation == FOLDER_LIST else "item_id"]
        if not (
            data.get("item_id") == selected
            and data.get("account_id") == grant.account_id
            and data.get("dropbox_subject") == grant.subject
            and data.get("root") == asdict(grant.root)
            and data.get("grant_namespace") == NAMESPACE
            and type(data.get("connection_revision")) is int
            and data["connection_revision"] == grant.revision
            and type(data.get("admission_epoch")) is int
            and data["admission_epoch"] == grant.account_epoch
            and type(data.get("account_epoch")) is int
            and data["account_epoch"] == grant.account_epoch
            and data["item"]["kind"] == admitted_items(grant.items)[selected]
        ):
            return False
        receipt_counts(operation, selected_args, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    if operation == METADATA_GET:
        return "Please confirm one exact admitted Dropbox item ID (id:…), not a path, name or link."
    return "Please confirm one exact admitted Dropbox folder ID (id:…), optionally with a limit from 1 to 20. I can only read one nonrecursive page."


CLARIFY = "Would you like metadata for an exact Dropbox file or folder ID, or one bounded metadata listing from an exact admitted folder ID?"
NOT_ADMITTED = (
    "That exact Dropbox item or folder is unavailable under your separate saved metadata-read authorization."
)
