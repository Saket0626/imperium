"""Exact current owner-selected Smartsheet literal cell review."""

import re
from .contracts import ProviderError
from .smartsheet_provider import (
    CELL_GET,
    NAMESPACE,
    SCOPES,
    SmartsheetGrant,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
    _ERR,
)

_META = re.compile(
    r'(?i:Read Smartsheet cell sheet ID) "('
    + _ID_PATTERN
    + r')" (?i:row ID) "('
    + _ID_PATTERN
    + r')" (?i:column ID) "('
    + _ID_PATTERN
    + r')"\.?',
    re.ASCII,
)
_MASK = re.compile(r'(?i:\b(?:sheet|row|column) ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 200 or operation != CELL_GET:
        return None
    try:
        if m := _META.fullmatch(text.strip()):
            return canonical_arguments(operation, {"sheet_id": m[1], "row_id": m[2], "column_id": m[3]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return _MASK.sub("admitted cell identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(CELL_GET, args)
        return (
            type(grant) is SmartsheetGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and all(selected[field] == getattr(grant, field) for field in ("sheet_id", "row_id", "column_id"))
        )
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(CELL_GET, args, data)
        return (
            data["account_id"] == grant.account_id
            and data["smartsheet_subject"] == grant.subject
            and data["smartsheet_account_id"] == grant.smartsheet_account_id
            and data["client_id"] == grant.client_id
            and data["api_host"] == grant.api_host
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm your exact admitted Smartsheet sheet, row and column IDs."


CLARIFY = details_reply(CELL_GET)
NOT_ADMITTED = "That cell is not available under your separate saved Smartsheet owner authorization."
