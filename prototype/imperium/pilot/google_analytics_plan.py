"""Exact reviewed Google Analytics literal requests."""

import re
from .contracts import ProviderError
from .google_analytics_provider import (
    PROPERTY_GET,
    ACTIVE_USERS,
    NAMESPACE,
    SCOPES,
    GoogleAnalyticsGrant,
    admitted_ids,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
    _ERR,
)

_META = re.compile(
    r'(?i:Read Google Analytics metadata for property ID) "(' + _ID_PATTERN + r')"\.?', re.ASCII
)
_REPORT = re.compile(
    r'(?i:Read Google Analytics active users for property ID) "('
    + _ID_PATTERN
    + r')" (?i:from) ([0-9]{4}-[0-9]{2}-[0-9]{2}) (?i:through) ([0-9]{4}-[0-9]{2}-[0-9]{2})\.?',
    re.ASCII,
)
_MASK = re.compile(r'(?i:\bproperty ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 250:
        return None
    try:
        if operation == PROPERTY_GET and (m := _META.fullmatch(text.strip())):
            return canonical_arguments(operation, {"property_id": m[1]})
        if operation == ACTIVE_USERS and (m := _REPORT.fullmatch(text.strip())):
            return canonical_arguments(operation, {"property_id": m[1], "start_date": m[2], "end_date": m[3]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return _MASK.sub("admitted property identifier ", text) if type(text) is str else ""


def _operation(args):
    return PROPERTY_GET if set(args) == {"property_id"} else ACTIVE_USERS


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(_operation(args), args)
        return (
            type(grant) is GoogleAnalyticsGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected["property_id"] in admitted_ids(grant.property_ids)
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
            and data["analytics_account_id"] == grant.analytics_account_id
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm the exact admitted Google Analytics property ID and, for active users, an explicit range of up to 31 completed days."


CLARIFY = details_reply(PROPERTY_GET)
NOT_ADMITTED = "That property is not available under your separate saved Google Analytics read authorization."
