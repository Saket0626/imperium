"""Closed literal exact Miro board metadata read planning and receipt binding."""
import re
from .contracts import ProviderError
from .miro_provider import (NAMESPACE, SCOPES, BOARD_GET, MiroGrant, _admitted,
                               canonical_arguments, _receipt_counts, _ERR, _ID_PATTERN)

_LITERAL = re.compile(r'(?i:Read Miro metadata for board ID) "(' + _ID_PATTERN + r')"\.?', re.ASCII)
_MASK = re.compile(r'(?i:\bboard ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)



def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 250 or operation != BOARD_GET:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(operation, {"board_id": match[1]})
    except ProviderError:
        return None


def mask_literals(text):
    return _MASK.sub("admitted Miro board identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(BOARD_GET, args)
        return (type(grant) is MiroGrant and grant.namespace == NAMESPACE and
                grant.grant_context == "expiring-user-oauth" and type(grant.scopes) is frozenset and grant.scopes == SCOPES and _admitted(grant, selected))
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(BOARD_GET, args, data)
        return (data["account_id"] == grant.account_id and data["miro_subject"] == grant.subject
                and data["team_id"] == grant.team_id and data["grant_namespace"] == NAMESPACE and data["connection_revision"] == grant.revision
                and data["admission_epoch"] == grant.account_epoch and data["account_epoch"] == grant.account_epoch)
    except _ERR:
        return False


def details_reply(operation):
    return 'Confirm the exact admitted Miro board ID for this metadata read.'


CLARIFY = details_reply(BOARD_GET)
NOT_ADMITTED = "That exact Miro board is not available under your separate saved Miro read authorization."
