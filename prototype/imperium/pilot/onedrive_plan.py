"""Exact owner literal proof for admitted OneDrive item reads."""

import re
from .contracts import ProviderError
from .onedrive_provider import (
    ITEM_GET,
    FOLDER_LIST,
    NAMESPACE,
    SCOPES,
    OneDriveGrant,
    admitted_items,
    opaque_id,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
)

_LITERAL = rf'(?:"({_ID_PATTERN})"|({_ID_PATTERN}))'
_META = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?onedrive\s+(?:item\s+)?metadata\s+for\s+item\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_LIST = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?onedrive\s+(?:children|items|folder\s+contents)\s+from\s+folder\s+id\s+)"
    + _LITERAL
    + r"(?:(?i:\s+limit\s+)([0-9]{1,2}))?\.?",
    re.ASCII,
)
_MASK = re.compile(
    r'(?i:\b(?:folder|item)\s+id\s+)(?:"'
    + _ID_PATTERN
    + r'"|'
    + _ID_PATTERN
    + r")(?![A-Za-z0-9_!:/%=-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or type(operation) is not str:
        return None
    text = text.strip()
    try:
        if operation == ITEM_GET and (match := _META.fullmatch(text)) is not None:
            return canonical_arguments(operation, {"item_id": match[1] or match[2]})
        if operation == FOLDER_LIST and (match := _LIST.fullmatch(text)) is not None:
            args = {"item_id": match[1] or match[2]}
            if match[3] is not None:
                args["max_results"] = int(match[3])
            return canonical_arguments(operation, args)
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _MASK.sub("item ID ", text) if type(text) is str else ""


def _operation(args):
    return ITEM_GET if type(args) is dict and set(args) == {"item_id"} else FOLDER_LIST


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(_operation(args), args)["item_id"]
        return (
            type(grant) is OneDriveGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and opaque_id(grant.drive_id) == grant.drive_id
            and selected in admitted_items(grant.items)
            and (_operation(args) != FOLDER_LIST or admitted_items(grant.items)[selected] == "folder")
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
            data.get("item_id") == selected["item_id"]
            and data.get("account_id") == grant.account_id
            and data.get("microsoft_subject") == grant.subject
            and data.get("microsoft_tenant_id") == grant.tenant_id
            and data.get("drive_id") == grant.drive_id
            and type(data.get("item")) is dict
            and data["item"].get("kind") == admitted_items(grant.items)[selected["item_id"]]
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
    if operation == ITEM_GET:
        return "Please confirm one exact admitted OneDrive item ID for metadata."
    return "Please confirm one exact admitted OneDrive folder ID, optionally with a limit from 1 to 25 items. Only immediate metadata is available."


CLARIFY = "Would you like OneDrive item metadata or one bounded first page of immediate metadata from an exact admitted folder ID?"
NOT_ADMITTED = "That item isn't available under your separate saved OneDrive read authorization."
