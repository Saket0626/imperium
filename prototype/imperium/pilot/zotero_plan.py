"""Exact personal Zotero bibliography record review."""

import re
from .contracts import ProviderError
from .zotero_provider import (
    ITEM_GET,
    NAMESPACE,
    SCOPES,
    ZoteroGrant,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
    _ERR,
)

_META = re.compile(r'(?i:Read Zotero bibliography item key) "(' + _ID_PATTERN + r')"\.?', re.ASCII)
_MASK = re.compile(r'(?i:\bitem key\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 150 or operation != ITEM_GET:
        return None
    try:
        if m := _META.fullmatch(text.strip()):
            return canonical_arguments(operation, {"item_key": m[1]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return _MASK.sub("admitted item identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(ITEM_GET, args)
        return (
            type(grant) is ZoteroGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected["item_key"] == grant.item_key
        )
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(ITEM_GET, args, data)
        return (
            data["account_id"] == grant.account_id
            and data["zotero_subject"] == grant.subject
            and data["item_type"] == grant.item_type
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm your exact admitted Zotero bibliography item key."


CLARIFY = details_reply(ITEM_GET)
NOT_ADMITTED = "That bibliography item is not available under your separate saved Zotero owner authorization."
