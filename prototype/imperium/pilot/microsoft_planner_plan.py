"""Exact selected own Microsoft Planner plan metadata literal review."""

import re
from .contracts import ProviderError
from .microsoft_planner_provider import (
    PLAN_GET,
    NAMESPACE,
    SCOPES,
    MicrosoftPlannerGrant,
    admitted_ids,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
    _ERR,
)

_META = re.compile(r'(?i:Read Microsoft Planner metadata for plan ID) "(' + _ID_PATTERN + r')"\.?', re.ASCII)
_MASK = re.compile(r'(?i:\bplan ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 150 or operation != PLAN_GET:
        return None
    try:
        if m := _META.fullmatch(text.strip()):
            return canonical_arguments(operation, {"plan_id": m[1]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return _MASK.sub("admitted plan identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(PLAN_GET, args)
        return (
            type(grant) is MicrosoftPlannerGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected["plan_id"] in admitted_ids(grant.plan_ids)
        )
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(PLAN_GET, args, data)
        return (
            data["account_id"] == grant.account_id
            and data["microsoft_subject"] == grant.subject
            and data["microsoft_tenant_id"] == grant.tenant_id
            and data["group_id"] == grant.group_id
            and data["client_id"] == grant.client_id
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm one exact admitted Microsoft Planner plan ID from your selected group."


CLARIFY = details_reply(PLAN_GET)
NOT_ADMITTED = "That plan is not available under your separate saved Microsoft Planner read authorization."
