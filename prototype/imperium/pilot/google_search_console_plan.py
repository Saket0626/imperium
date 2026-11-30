"""Exact reviewed Google Search Console literal requests."""

import re
from .contracts import ProviderError
from .google_search_console_provider import (
    PROPERTY_GET,
    PERFORMANCE_GET,
    NAMESPACE,
    SCOPES,
    GoogleSearchConsoleGrant,
    admitted_ids,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
    _ERR,
)

_META = re.compile(
    r'(?i:Read Google Search Console metadata for property) "(' + _ID_PATTERN + r')"\.?', re.ASCII
)
_REPORT = re.compile(
    r'(?i:Read Google Search Console web performance for property) "('
    + _ID_PATTERN
    + r')" (?i:on) ([0-9]{4}-[0-9]{2}-[0-9]{2})\.?',
    re.ASCII,
)
_MASK = re.compile(r'(?i:\bproperty\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 400:
        return None
    try:
        if operation == PROPERTY_GET and (m := _META.fullmatch(text.strip())):
            return canonical_arguments(operation, {"site_property": m[1]})
        if operation == PERFORMANCE_GET and (m := _REPORT.fullmatch(text.strip())):
            return canonical_arguments(operation, {"site_property": m[1], "date": m[2]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return _MASK.sub("admitted property identifier ", text) if type(text) is str else ""


def _operation(args):
    return PROPERTY_GET if set(args) == {"site_property"} else PERFORMANCE_GET


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(_operation(args), args)
        return (
            type(grant) is GoogleSearchConsoleGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected["site_property"] in admitted_ids(grant.property_ids)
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
            and data["google_subject"] == grant.subject
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm the exact admitted Google Search Console property and, for web performance, one explicit completed Pacific day."


CLARIFY = details_reply(PROPERTY_GET)
NOT_ADMITTED = (
    "That property is not available under your separate saved Google Search Console read authorization."
)
