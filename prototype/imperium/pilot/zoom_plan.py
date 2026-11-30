"""Closed literal Zoom self-hosted upcoming meeting review and receipt binding."""
import re

from .contracts import ProviderError
from .zoom_provider import (NAMESPACE, SCOPES, MEETINGS_LIST, ZoomGrant, _admitted,
                            canonical_arguments, _receipt_counts, _ERR, _ID_PATTERN)

_LITERAL = re.compile(r'(?i:Read Zoom upcoming hosted meetings for user ID) "(' + _ID_PATTERN + r')" (?i:limit) ([1-9]|10)\.?', re.ASCII)
_MASK = re.compile(r'(?i:\buser ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 300 or operation != MEETINGS_LIST:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(operation, {"user_id": match[1], "max_results": int(match[2])})
    except ProviderError:
        return None


def mask_literals(text):
    return _MASK.sub("admitted Zoom self identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(MEETINGS_LIST, args)
        return (type(grant) is ZoomGrant and grant.namespace == NAMESPACE and
                type(grant.scopes) is frozenset and grant.scopes == SCOPES and _admitted(grant, selected))
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(MEETINGS_LIST, args, data)
        return (data["account_id"] == grant.account_id and data["zoom_subject"] == grant.subject
                and data["zoom_account_id"] == grant.zoom_account_id
                and data["grant_namespace"] == NAMESPACE and data["connection_revision"] == grant.revision
                and data["admission_epoch"] == grant.account_epoch and data["account_epoch"] == grant.account_epoch)
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm your exact admitted Zoom user ID and first-page limit (up to ten hosted meetings)."


CLARIFY = details_reply(MEETINGS_LIST)
NOT_ADMITTED = "That exact Zoom user is not available under your separate saved self-meeting read authorization."
