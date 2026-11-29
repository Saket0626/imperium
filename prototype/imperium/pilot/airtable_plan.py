"""Closed Airtable literal target/field plan and receipt pinning."""

import re

from .contracts import ProviderError
from .airtable_provider import (
    NAMESPACE,
    SCOPES,
    RECORDS_LIST,
    AirtableGrant,
    _admitted,
    canonical_arguments,
    _receipt_counts,
    _ERR,
)


_BASE = r"app[A-Za-z0-9]{14}"
_TABLE = r"tbl[A-Za-z0-9]{14}"
_FIELD = r"fld[A-Za-z0-9]{14}"
_LITERAL = re.compile(
    r'(?i:Read Airtable records for base ID) "('
    + _BASE
    + r')" (?i:table ID) "('
    + _TABLE
    + r')" (?i:field IDs) "('
    + _FIELD
    + r"(?:,"
    + _FIELD
    + r'){0,3})" (?i:limit) ([1-9]|10)\.?',
    re.ASCII,
)
_MASK = re.compile(
    r'(?i:\b(?:base|table|field) ID[s]?\s+)(?:"(?:'
    + _BASE
    + "|"
    + _TABLE
    + "|"
    + _FIELD
    + r")(?:,"
    + _FIELD
    + r'){0,3}"|(?:'
    + _BASE
    + "|"
    + _TABLE
    + "|"
    + _FIELD
    + r"))(?![A-Za-z0-9_-]|\.[A-Za-z0-9])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 400 or operation != RECORDS_LIST:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(
            operation,
            {
                "base_id": match[1],
                "table_id": match[2],
                "field_ids": match[3].split(","),
                "max_results": int(match[4]),
            },
        )
    except ProviderError:
        return None


def mask_literals(text):
    return _MASK.sub("admitted Airtable identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(RECORDS_LIST, args)
        return (
            type(grant) is AirtableGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and _admitted(grant, selected)
        )
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(RECORDS_LIST, args, data)
        return (
            data["account_id"] == grant.account_id
            and data["airtable_subject"] == grant.subject
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Please confirm the exact admitted Airtable base, table, one to four field IDs and first-page limit (up to ten records)."


CLARIFY = details_reply(RECORDS_LIST)
NOT_ADMITTED = "That exact base, table or selected fields are not available under your separate saved Airtable read authorization."
