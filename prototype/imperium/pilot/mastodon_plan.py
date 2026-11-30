"""Exact personal Mastodon personal list metadata review."""

import re
from .contracts import ProviderError
from .mastodon_provider import (
    LIST_GET,
    NAMESPACE,
    SCOPES,
    MastodonGrant,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
    _ERR,
)

_META = re.compile(r'(?i:Read Mastodon list metadata ID) "(' + _ID_PATTERN + r')"\.?', re.ASCII)
_MASK = re.compile(r'(?i:\bmetadata ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 150 or operation != LIST_GET:
        return None
    try:
        if m := _META.fullmatch(text.strip()):
            return canonical_arguments(operation, {"list_id": m[1]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return _MASK.sub("admitted list identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(LIST_GET, args)
        return (
            type(grant) is MastodonGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected["list_id"] == grant.list_id
        )
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(LIST_GET, args, data)
        return (
            data["account_id"] == grant.account_id
            and data["mastodon_subject"] == grant.subject
            and data["app_id"] == grant.app_id
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm your exact admitted Mastodon list metadata ID."


CLARIFY = details_reply(LIST_GET)
NOT_ADMITTED = "That list is not available under your separate saved Mastodon owner authorization."
