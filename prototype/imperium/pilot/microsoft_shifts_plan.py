"""Exact selected self-assigned Microsoft Shifts shift metadata literal review."""

import re
from .contracts import ProviderError
from .microsoft_shifts_provider import (
    SHIFT_GET,
    NAMESPACE,
    SCOPES,
    ENTITLEMENT,
    TEAM_PATTERN,
    MicrosoftShiftsGrant,
    admitted_ids,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
    _ERR,
)

_META = re.compile(
    r'(?i:Read Microsoft Shifts metadata for team ID) "('
    + TEAM_PATTERN
    + r')" (?i:shift ID) "('
    + _ID_PATTERN
    + r')"\.?',
    re.ASCII,
)
_TEAM_MASK = re.compile(r'(?i:\bteam ID\s+)"' + TEAM_PATTERN + r'"', re.ASCII)
_MASK = re.compile(r'(?i:\bshift ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 180 or operation != SHIFT_GET:
        return None
    try:
        if m := _META.fullmatch(text.strip()):
            return canonical_arguments(operation, {"team_id": m[1], "shift_id": m[2]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return (
        _TEAM_MASK.sub("admitted team identifier ", _MASK.sub("admitted shift identifier ", text))
        if type(text) is str
        else ""
    )


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(SHIFT_GET, args)
        return (
            type(grant) is MicrosoftShiftsGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and grant.entitlement == ENTITLEMENT
            and selected["team_id"] == grant.team_id
            and selected["shift_id"] in admitted_ids(grant.shift_ids)
        )
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(SHIFT_GET, args, data)
        return (
            data["account_id"] == grant.account_id
            and data["microsoft_subject"] == grant.subject
            and data["microsoft_tenant_id"] == grant.tenant_id
            and data["team_id"] == grant.team_id
            and data["client_id"] == grant.client_id
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm the exact admitted Microsoft Shifts team ID and shift ID."


CLARIFY = details_reply(SHIFT_GET)
NOT_ADMITTED = "That shift is not available under your separate saved Microsoft Shifts read authorization."
