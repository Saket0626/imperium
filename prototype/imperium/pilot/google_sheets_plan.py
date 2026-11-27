"""Literal, separate owner proof for a bounded read; no model-resolved targets."""

import json
import re

from .contracts import ProviderError
from .google_sheets_provider import (
    METADATA,
    RANGE_READ,
    NAMESPACE,
    SCOPES,
    SheetsGrant,
    admitted_ids,
    canonical_arguments,
)


_PREFIX = r"read\s+google\s+sheets\s+"
_FILE = r"spreadsheet\s+id\s+([A-Za-z0-9_-]{1,256})"
_META = re.compile(_PREFIX + r"metadata\s+for\s+" + _FILE + r"\.?", re.I | re.ASCII)
_RANGE = re.compile(
    _PREFIX
    + _FILE
    + r'\s+sheet\s+("(?:[^"\\\r\n]|\\["\\/bfnrt]|\\u[0-9a-fA-F]{4}){1,600}")\s+range\s+([A-Za-z0-9:]{1,30})\.?',
    re.I | re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1500 or type(operation) is not str:
        return None
    parser = {METADATA: _META, RANGE_READ: _RANGE}.get(operation)
    if parser is None or (match := parser.fullmatch(text.strip())) is None:
        return None
    args = {"spreadsheet_id": match[1]}
    try:
        if operation == RANGE_READ:
            args |= {"sheet_title": json.loads(match[2]), "range": match[3]}
        return canonical_arguments(operation, args)
    except (ValueError, ProviderError):
        return None


def mask_literals(text):
    """Mask literal input only; a title or ID must not select another app."""
    if type(text) is not str:
        return ""
    text = re.sub(r'"(?:[^"\\]|\\.)*"', " ", text)
    return re.sub(_FILE, "spreadsheet id ", text, flags=re.I | re.ASCII)


def matches_admitted(grant, args):
    try:
        operation = METADATA if type(args) is dict and set(args) == {"spreadsheet_id"} else RANGE_READ
        selected = canonical_arguments(operation, args)["spreadsheet_id"]
        return (
            type(grant) is SheetsGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected in admitted_ids(grant.spreadsheet_ids)
        )
    except ProviderError:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    if not (
        data.get("spreadsheet_id") == args["spreadsheet_id"]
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
    if "range" in args:
        selected = canonical_arguments(RANGE_READ, args)
        return data.get("range") == selected["range"] and data.get("sheet_title") == selected["sheet_title"]
    return data.get("content_retrieved") is False


def details_reply(operation):
    if operation == METADATA:
        return "Please confirm one exact admitted spreadsheet ID."
    return "Please confirm the spreadsheet ID, exact sheet title in quotes, and a finite A1 range (for example B2:D5)."


CLARIFY = (
    "Should I read the metadata or a bounded user-entered cell range from one exact admitted spreadsheet?"
)
NOT_ADMITTED = "That spreadsheet isn't available under your separate saved Google Sheets read authorization."
