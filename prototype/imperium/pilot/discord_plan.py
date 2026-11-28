"""Closed owner literal dispatch and receipt pins for Discord guild text reads."""

import re
from .contracts import ProviderError
from .discord_provider import (
    CHANNEL_GET,
    MESSAGES_LIST,
    NAMESPACE,
    SCOPES,
    METADATA_SCOPES,
    DiscordGrant,
    admitted_channels,
    canonical_arguments,
    receipt_counts,
)

_ID = r"[1-9][0-9]{16,19}"
_LITERAL = r'(?:"(' + _ID + r')"|(' + _ID + r"))"
_META = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?discord\s+(?:channel\s+)?metadata\s+for\s+channel\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_PAGE = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?discord\s+(?:recent\s+)?messages?\s+from\s+channel\s+id\s+)"
    + _LITERAL
    + r"(?:(?i:\s+limit\s+)([0-9]{1,2}))?\.?",
    re.ASCII,
)
_COUNT = re.compile(
    r"(?i:(?:read|check|show)\s+(?:the\s+)?)([0-9]{1,2})(?i:\s+(?:recent\s+)?discord\s+messages\s+from\s+channel\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_MASK = re.compile(r"(?i:\bchannel\s+id\s+)(?:\"" + _ID + r"\"|" + _ID + r")(?![0-9])", re.ASCII)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or type(operation) is not str:
        return None
    try:
        value = text.strip()
        if operation == CHANNEL_GET and (match := _META.fullmatch(value)) is not None:
            return canonical_arguments(operation, {"channel_id": match[1] or match[2]})
        if operation == MESSAGES_LIST:
            if (match := _PAGE.fullmatch(value)) is not None:
                args = {"channel_id": match[1] or match[2]}
                if match[3] is not None:
                    args["max_results"] = int(match[3])
                return canonical_arguments(operation, args)
            if (match := _COUNT.fullmatch(value)) is not None:
                return canonical_arguments(
                    operation, {"channel_id": match[2] or match[3], "max_results": int(match[1])}
                )
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _MASK.sub("channel ID ", text) if type(text) is str else ""


def _operation(args):
    return CHANNEL_GET if type(args) is dict and set(args) == {"channel_id"} else MESSAGES_LIST


def matches_admitted(grant, args):
    try:
        operation = _operation(args)
        selected = canonical_arguments(operation, args)["channel_id"]
        scopes = SCOPES if operation == MESSAGES_LIST else METADATA_SCOPES
        return (
            type(grant) is DiscordGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes in (METADATA_SCOPES, SCOPES)
            and scopes <= grant.scopes
            and selected in admitted_channels(grant.channel_ids)
        )
    except (ProviderError, ValueError, TypeError):
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        operation = _operation(args)
        selected = canonical_arguments(operation, args)
        if not (
            data.get("channel_id") == selected["channel_id"]
            and data.get("account_id") == grant.account_id
            and data.get("discord_subject") == grant.subject
            and data.get("guild_id") == grant.guild_id
            and data.get("application_id") == grant.application_id
            and data.get("owner_user_id") == grant.owner_user_id
            and data.get("grant_namespace") == NAMESPACE
            and type(data.get("connection_revision")) is int
            and data["connection_revision"] == grant.revision
            and type(data.get("account_epoch")) is int
            and data["account_epoch"] == grant.account_epoch
            and type(data.get("admission_epoch")) is int
            and data["admission_epoch"] == grant.account_epoch
        ):
            return False
        receipt_counts(operation, selected, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    if operation == CHANNEL_GET:
        return "Please confirm one exact admitted Discord text channel ID."
    return "Please confirm one exact admitted Discord text channel ID, optionally with a limit from 1 to 10 recent messages."


CLARIFY = "Would you like metadata for an exact Discord text channel, or one bounded recent message page if its bot is authorized?"
NOT_ADMITTED = "That channel or read is not available under your separate saved Discord bot authorization."
