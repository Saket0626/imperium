"""Exact selected Microsoft Lists metadata and literal Title review."""

import re
from .contracts import ProviderError
from .microsoft_lists_provider import (
    LIST_GET,
    ITEM_GET,
    NAMESPACE,
    SCOPES,
    MicrosoftListsGrant,
    admitted_items,
    canonical_arguments,
    _receipt_counts,
    _GUID_PATTERN,
    _ITEM_PATTERN,
    _ERR,
)

_META = re.compile(r'(?i:Read Microsoft Lists metadata for list ID) "(' + _GUID_PATTERN + r')"\.?', re.ASCII)
_ITEM = re.compile(
    r'(?i:Read Microsoft Lists item title for list ID) "('
    + _GUID_PATTERN
    + r')" (?i:item ID) "('
    + _ITEM_PATTERN
    + r')"\.?',
    re.ASCII,
)
_MASK = re.compile(r'(?i:\b(?:list|item) ID\s+)"(?:' + _GUID_PATTERN + "|" + _ITEM_PATTERN + r')"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 220:
        return None
    try:
        if operation == LIST_GET and (m := _META.fullmatch(text.strip())):
            return canonical_arguments(operation, {"list_id": m[1]})
        if operation == ITEM_GET and (m := _ITEM.fullmatch(text.strip())):
            return canonical_arguments(operation, {"list_id": m[1], "item_id": m[2]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return _MASK.sub("admitted identifier ", text) if type(text) is str else ""


def _operation(args):
    return LIST_GET if set(args) == {"list_id"} else ITEM_GET


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(_operation(args), args)
        return (
            type(grant) is MicrosoftListsGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected["list_id"] == grant.list_id
            and ("item_id" not in selected or selected["item_id"] in admitted_items(grant.items))
        )
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(_operation(args), args, data)
        return (
            data["account_id"] == grant.account_id
            and data["microsoft_subject"] == grant.subject
            and data["microsoft_tenant_id"] == grant.tenant_id
            and data["site_id"] == grant.site_id
            and data["list_id"] == grant.list_id
            and data["client_id"] == grant.client_id
            and (
                "item_id" not in args
                or data["item_unique_id"] == admitted_items(grant.items)[args["item_id"]]
            )
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm the exact admitted Microsoft Lists list ID and, for an item title, exact item ID."


CLARIFY = details_reply(LIST_GET)
NOT_ADMITTED = "That Microsoft Lists target is not available under your separate saved read authorization."
