"""Exact personal Vimeo standard video metadata review."""

import re
from .contracts import ProviderError
from .vimeo_provider import (
    VIDEO_GET,
    NAMESPACE,
    SCOPES,
    VimeoGrant,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
    _ERR,
)

_META = re.compile(r'(?i:Read Vimeo video metadata ID) "(' + _ID_PATTERN + r')"\.?', re.ASCII)
_MASK = re.compile(r'(?i:\bmetadata ID\s+)"' + _ID_PATTERN + r'"', re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 150 or operation != VIDEO_GET:
        return None
    try:
        if m := _META.fullmatch(text.strip()):
            return canonical_arguments(operation, {"video_id": m[1]})
    except ProviderError:
        pass
    return None


def mask_literals(text):
    return _MASK.sub("admitted video identifier ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(VIDEO_GET, args)
        return (
            type(grant) is VimeoGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected["video_id"] == grant.video_id
        )
    except _ERR:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        _receipt_counts(VIDEO_GET, args, data)
        return (
            data["account_id"] == grant.account_id
            and data["vimeo_subject"] == grant.subject
            and data["app_id"] == grant.app_id
            and data["grant_namespace"] == NAMESPACE
            and data["connection_revision"] == grant.revision
            and data["admission_epoch"] == grant.account_epoch
            and data["account_epoch"] == grant.account_epoch
        )
    except _ERR:
        return False


def details_reply(operation):
    return "Confirm your exact admitted Vimeo video metadata ID."


CLARIFY = details_reply(VIDEO_GET)
NOT_ADMITTED = "That video is not available under your separate saved Vimeo owner authorization."
