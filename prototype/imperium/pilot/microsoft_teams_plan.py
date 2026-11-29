"""Exact owner literal proof for independent Teams channel metadata."""

import re
from .contracts import ProviderError
from .microsoft_teams_provider import (
    CHANNEL_GET,
    NAMESPACE,
    SCOPES,
    MicrosoftTeamsGrant,
    ChannelBinding,
    admitted_channels,
    canonical_arguments,
    _receipt_counts,
    _CHANNEL_PATTERN,
)

_TEAM = r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}"
_TEAM_LITERAL = rf'(?:"({_TEAM})"|({_TEAM}))'
_CHANNEL_LITERAL = rf'(?:"({_CHANNEL_PATTERN})"|({_CHANNEL_PATTERN}))'
_META = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?microsoft\s+teams\s+channel\s+metadata\s+for\s+team\s+id\s+)"
    + _TEAM_LITERAL
    + r"(?i:\s+(?:and\s+)?channel\s+id\s+)"
    + _CHANNEL_LITERAL
    + r"\.?",
    re.ASCII,
)
_TEAM_MASK = re.compile(r'(?i:\bteam\s+id\s+)(?:"' + _TEAM + r'"|' + _TEAM + r")(?![0-9A-Za-z_%-])", re.ASCII)
_CHANNEL_MASK = re.compile(
    r'(?i:\bchannel\s+id\s+)(?:"'
    + _CHANNEL_PATTERN
    + r'"|'
    + _CHANNEL_PATTERN
    + r")(?![0-9A-Za-z_@:%/-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or operation != CHANNEL_GET:
        return None
    try:
        if (match := _META.fullmatch(text.strip())) is not None:
            return canonical_arguments(
                operation, {"team_id": match[1] or match[2], "channel_id": match[3] or match[4]}
            )
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _CHANNEL_MASK.sub("channel ID ", _TEAM_MASK.sub("team ID ", text)) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = ChannelBinding(**canonical_arguments(CHANNEL_GET, args))
        return (
            type(grant) is MicrosoftTeamsGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected in admitted_channels(grant.channels)
        )
    except ProviderError:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        selected = canonical_arguments(CHANNEL_GET, args)
        if not (
            all(data.get(key) == value for key, value in selected.items())
            and data.get("account_id") == grant.account_id
            and data.get("microsoft_subject") == grant.subject
            and data.get("microsoft_tenant_id") == grant.tenant_id
            and data.get("grant_namespace") == NAMESPACE
            and type(data.get("connection_revision")) is int
            and data["connection_revision"] == grant.revision
            and type(data.get("admission_epoch")) is int
            and data["admission_epoch"] == grant.account_epoch
            and type(data.get("account_epoch")) is int
            and data["account_epoch"] == grant.account_epoch
        ):
            return False
        _receipt_counts(CHANNEL_GET, selected, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    return "Please confirm the exact admitted Microsoft Teams team ID and standard channel ID for its basic metadata."


CLARIFY = "Would you like me to read basic metadata for one exact admitted Microsoft Teams team and standard channel ID? No messages or members are available."
NOT_ADMITTED = "That exact team and channel pair is not available under your separate saved Microsoft Teams read authorization."
