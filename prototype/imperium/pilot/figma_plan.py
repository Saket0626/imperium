"""Closed literal exact Figma file metadata read planning and receipt binding."""
import re
from .contracts import ProviderError
from .figma_provider import (NAMESPACE, SCOPES, FILE_GET, FigmaGrant, _admitted,
                               canonical_arguments, _receipt_counts, _ERR, _ID_PATTERN)

_LITERAL = re.compile(r'(?i:Read Figma metadata for file key) "(' + _ID_PATTERN + r')"\.?', re.ASCII)
_MASK = re.compile(r'(?i:\bfile key\s+)"' + _ID_PATTERN + r'"', re.ASCII)



def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 250 or operation != FILE_GET:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(operation, {"file_key": match[1]})
    except ProviderError:
        return None


def mask_literals(text):
    return _MASK.sub("admitted Figma file identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(FILE_GET, args)
        return (type(grant) is FigmaGrant and grant.namespace == NAMESPACE and
                type(grant.scopes) is frozenset and grant.scopes == SCOPES and _admitted(grant, selected))
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(FILE_GET, args, data)
        return (data["account_id"] == grant.account_id and data["figma_subject"] == grant.subject
                and data["grant_namespace"] == NAMESPACE and data["connection_revision"] == grant.revision
                and data["admission_epoch"] == grant.account_epoch and data["account_epoch"] == grant.account_epoch)
    except _ERR:
        return False


def details_reply(operation):
    return 'Confirm the exact admitted Figma Design file key for this metadata read.'


CLARIFY = details_reply(FILE_GET)
NOT_ADMITTED = "That exact Figma Design file is not available under your separate saved Figma read authorization."
