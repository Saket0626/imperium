"""Closed literal exact Jira issue metadata read planning and receipt binding."""
import re
from .contracts import ProviderError
from .jira_provider import (NAMESPACE, SCOPES, ISSUE_GET, JiraGrant, _admitted,
                               canonical_arguments, _receipt_counts, _ERR, _ID_PATTERN)

_LITERAL = re.compile(r'(?i:Read Jira metadata for issue ID) "(' + _ID_PATTERN + r')"\.?', re.ASCII)
_MASK = re.compile(r'(?i:\bissue ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)



def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 250 or operation != ISSUE_GET:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(operation, {"issue_id": match[1]})
    except ProviderError:
        return None


def mask_literals(text):
    return _MASK.sub("admitted Jira issue identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(ISSUE_GET, args)
        return (type(grant) is JiraGrant and grant.namespace == NAMESPACE and
                grant.grant_context == "site-restricted" and type(grant.scopes) is frozenset and grant.scopes == SCOPES and _admitted(grant, selected))
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(ISSUE_GET, args, data)
        return (data["account_id"] == grant.account_id and data["jira_subject"] == grant.subject
                and data["cloud_id"] == grant.cloud_id and data["site_url"] == grant.site_url
                and data["grant_namespace"] == NAMESPACE and data["connection_revision"] == grant.revision
                and data["admission_epoch"] == grant.account_epoch and data["account_epoch"] == grant.account_epoch)
    except _ERR:
        return False


def details_reply(operation):
    return 'Confirm the exact admitted Jira issue ID for this metadata read.'


CLARIFY = details_reply(ISSUE_GET)
NOT_ADMITTED = "That exact Jira issue is not available under your separate saved Jira read authorization."
