"""Closed literal exact HubSpot company metadata read planning and receipt binding."""
import re
from .contracts import ProviderError
from .hubspot_provider import (NAMESPACE, SCOPES, COMPANY_GET, HubSpotGrant, _admitted,
                               canonical_arguments, _receipt_counts, _ERR, _ID_PATTERN)

_LITERAL = re.compile(r'(?i:Read HubSpot metadata for company ID) "(' + _ID_PATTERN + r')"\.?', re.ASCII)
_MASK = re.compile(r'(?i:\bcompany ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)



def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 250 or operation != COMPANY_GET:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(operation, {"company_id": match[1]})
    except ProviderError:
        return None


def mask_literals(text):
    return _MASK.sub("admitted HubSpot company identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(COMPANY_GET, args)
        return (type(grant) is HubSpotGrant and grant.namespace == NAMESPACE and
                type(grant.scopes) is frozenset and grant.scopes == SCOPES and _admitted(grant, selected))
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(COMPANY_GET, args, data)
        return (data["account_id"] == grant.account_id and data["hubspot_subject"] == grant.subject
                and data["portal_id"] == grant.portal_id and data["app_id"] == grant.app_id and data["client_id"] == grant.client_id
                and data["grant_namespace"] == NAMESPACE and data["connection_revision"] == grant.revision
                and data["admission_epoch"] == grant.account_epoch and data["account_epoch"] == grant.account_epoch)
    except _ERR:
        return False


def details_reply(operation):
    return 'Confirm the exact admitted HubSpot company ID for this metadata read.'


CLARIFY = details_reply(COMPANY_GET)
NOT_ADMITTED = "That exact HubSpot company is not available under your separate saved HubSpot read authorization."
