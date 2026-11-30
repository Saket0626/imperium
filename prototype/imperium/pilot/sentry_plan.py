"""Exact selected Sentry organization owner and accepted error aggregate grammar."""

import re
from .contracts import ProviderError
from .sentry_provider import (
    ORG_GET,
    ERROR_COUNT,
    NAMESPACE,
    SCOPES,
    SentryGrant,
    admitted_ids,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
    _ERR,
)

_META = re.compile(r'(?i:Read Sentry metadata for organization ID) "(' + _ID_PATTERN + r')"\.?', re.ASCII)
_REPORT = re.compile(
    r'(?i:Read Sentry accepted error count for organization ID) "('
    + _ID_PATTERN
    + r')" (?i:project ID) "('
    + _ID_PATTERN
    + r')" (?i:on) ([0-9]{4}-[0-9]{2}-[0-9]{2})\.?',
    re.ASCII,
)
_MASK = re.compile(r'(?i:\b(?:organization|project) ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 220:
        return None
    try:
        if operation == ORG_GET and (m := _META.fullmatch(text.strip())):
            return canonical_arguments(operation, {"organization_id": m[1]})
        if operation == ERROR_COUNT and (m := _REPORT.fullmatch(text.strip())):
            return canonical_arguments(operation, {"organization_id": m[1], "project_id": m[2], "date": m[3]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return _MASK.sub("admitted identifier ", text) if type(text) is str else ""


def _operation(args):
    return ORG_GET if set(args) == {"organization_id"} else ERROR_COUNT


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(_operation(args), args)
        return (
            type(grant) is SentryGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected["organization_id"] == grant.organization_id
            and ("project_id" not in selected or selected["project_id"] in admitted_ids(grant.project_ids))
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
            and data["sentry_subject"] == grant.subject
            and data["organization_id"] == grant.organization_id
            and data["client_id"] == grant.client_id
            and data["region"] == grant.region
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm the exact admitted Sentry organization ID and, for an accepted error count, exact project ID and completed UTC date."


CLARIFY = details_reply(ORG_GET)
NOT_ADMITTED = (
    "That Sentry target is not available under your separate saved owner-organization authorization."
)
