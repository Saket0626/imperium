"""Exact current owner assigned base Wrike work schedule review."""

import re
from .contracts import ProviderError
from .wrike_provider import (
    SCHEDULE_GET,
    NAMESPACE,
    SCOPES,
    WrikeGrant,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
    _ERR,
)

_META = re.compile(r'(?i:Read Wrike base work schedule ID) "(' + _ID_PATTERN + r')"\.?', re.ASCII)
_MASK = re.compile(r'(?i:\bschedule ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 150 or operation != SCHEDULE_GET:
        return None
    try:
        if m := _META.fullmatch(text.strip()):
            return canonical_arguments(operation, {"schedule_id": m[1]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return _MASK.sub("admitted schedule identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(SCHEDULE_GET, args)
        return (
            type(grant) is WrikeGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected["schedule_id"] == grant.schedule_id
        )
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(SCHEDULE_GET, args, data)
        return (
            data["account_id"] == grant.account_id
            and data["wrike_subject"] == grant.subject
            and data["wrike_account_id"] == grant.wrike_account_id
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
    return "Confirm your exact admitted Wrike base work schedule ID."


CLARIFY = details_reply(SCHEDULE_GET)
NOT_ADMITTED = "That schedule is not available under your separate saved Wrike owner authorization."
