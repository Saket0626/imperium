"""Exact owner-literal proof for independently admitted Outlook Mail folder reads."""

import re

from .contracts import ProviderError
from .outlook_mail_provider import (
    FOLDER_GET,
    MESSAGES_LIST,
    NAMESPACE,
    SCOPES,
    OutlookMailGrant,
    admitted_folders,
    canonical_arguments,
    _receipt_counts,
)


_ID = r"[A-Za-z0-9_+/-]{1,510}={0,2}"
_LITERAL = rf'(?:"({_ID})"|({_ID}))'
_META = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?outlook\s+mail\s+(?:folder\s+)?metadata\s+for\s+folder\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_LIST = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?outlook\s+mail\s+(?:messages?|message\s+metadata)\s+from\s+folder\s+id\s+)"
    + _LITERAL
    + r"(?:(?i:\s+limit\s+)([0-9]{1,2}))?\.?",
    re.ASCII,
)
_COUNT = re.compile(
    r"(?i:(?:read|check|show)\s+(?:the\s+)?)([0-9]{1,2})(?i:\s+outlook\s+mail\s+messages\s+from\s+folder\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_MASK = re.compile(
    r"(?i:\bfolder\s+id\s+)(?:\"" + _ID + r"\"|" + _ID + r")(?![A-Za-z0-9_+/=:%-]|\.[A-Za-z0-9_.])", re.ASCII
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or type(operation) is not str:
        return None
    text = text.strip()
    try:
        if operation == FOLDER_GET and (match := _META.fullmatch(text)) is not None:
            return canonical_arguments(operation, {"folder_id": match[1] or match[2]})
        if operation == MESSAGES_LIST:
            if (match := _LIST.fullmatch(text)) is not None:
                args = {"folder_id": match[1] or match[2]}
                if match[3] is not None:
                    args["max_results"] = int(match[3])
                return canonical_arguments(operation, args)
            if (match := _COUNT.fullmatch(text)) is not None:
                return canonical_arguments(
                    operation, {"folder_id": match[2] or match[3], "max_results": int(match[1])}
                )
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _MASK.sub("folder ID ", text) if type(text) is str else ""


def _operation(args):
    return FOLDER_GET if type(args) is dict and set(args) == {"folder_id"} else MESSAGES_LIST


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(_operation(args), args)["folder_id"]
        return (
            type(grant) is OutlookMailGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected in admitted_folders(grant.folder_ids)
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
            data.get("folder_id") == selected["folder_id"]
            and data.get("account_id") == grant.account_id
            and data.get("microsoft_subject") == grant.subject
            and data.get("microsoft_tenant_id") == grant.tenant_id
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
    if operation == FOLDER_GET:
        return "Please confirm one exact admitted Outlook Mail folder ID for its metadata."
    return "Please confirm one exact admitted Outlook Mail folder ID, optionally with a limit from 1 to 10 messages. Only basic metadata is available."


CLARIFY = "Would you like folder counts or one bounded page of basic Outlook Mail message metadata from an exact admitted folder ID?"
NOT_ADMITTED = "That folder isn't available under your separate saved Outlook Mail read authorization."
