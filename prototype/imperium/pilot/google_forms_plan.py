"""Exact owner literal proof for admitted Google Forms form reads."""

import re
from .contracts import ProviderError
from .google_forms_provider import (
    FORM_GET,
    NAMESPACE,
    SCOPES,
    GoogleFormsGrant,
    admitted_ids,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
)

_LITERAL = rf'(?:"({_ID_PATTERN})"|({_ID_PATTERN}))'
_META = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?google\s+forms\s+(?:form\s+)?metadata\s+for\s+form\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_MASK = re.compile(
    r'(?i:\bform\s+id\s+)(?:"'
    + _ID_PATTERN
    + r'"|'
    + _ID_PATTERN
    + r")(?![A-Za-z0-9_:/%=-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or type(operation) is not str:
        return None
    text = text.strip()
    try:
        if operation == FORM_GET and (match := _META.fullmatch(text)) is not None:
            return canonical_arguments(operation, {"form_id": match[1] or match[2]})
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _MASK.sub("form ID ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(FORM_GET, args)["form_id"]
        return (
            type(grant) is GoogleFormsGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected in admitted_ids(grant.form_ids)
        )
    except ProviderError:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        operation = FORM_GET
        selected = canonical_arguments(operation, args)
        if not (
            data.get("form_id") == selected["form_id"]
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
    return "Please confirm one exact admitted Google Forms form ID for its title and publication metadata."


CLARIFY = "Would you like me to read the title and available publication metadata of an exact admitted Google Forms form?"
NOT_ADMITTED = "That form is not available under your separate saved Google Forms read authorization."
