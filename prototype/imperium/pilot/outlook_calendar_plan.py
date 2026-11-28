"""Exact owner-literal proof of admitted Outlook Calendar and reviewed offset window."""

import re
from .contracts import ProviderError
from .outlook_calendar_provider import (
    CALENDAR_GET,
    EVENTS_LIST,
    NAMESPACE,
    SCOPES,
    OutlookCalendarGrant,
    admitted_calendars,
    canonical_arguments,
    _receipt_counts,
    _WINDOW_PATTERN,
)

_ID = r"[A-Za-z0-9_+/-]{1,510}={0,2}"
_LITERAL = rf'(?:"({_ID})"|({_ID}))'
_META = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?outlook\s+calendar\s+(?:calendar\s+)?metadata\s+for\s+calendar\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_EVENTS = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?outlook\s+calendar\s+(?:events?|event\s+metadata)\s+from\s+calendar\s+id\s+)"
    + _LITERAL
    + r"(?i:\s+from\s+)("
    + _WINDOW_PATTERN
    + r")(?i:\s+to\s+)("
    + _WINDOW_PATTERN
    + r")(?:(?i:\s+limit\s+)([0-9]{1,2}))?\.?",
    re.ASCII,
)
_MASK = re.compile(
    r"(?i:\bcalendar\s+id\s+)(?:\"" + _ID + r"\"|" + _ID + r")(?![A-Za-z0-9_+/=:%-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1400 or type(operation) is not str:
        return None
    text = text.strip()
    try:
        if operation == CALENDAR_GET and (match := _META.fullmatch(text)) is not None:
            return canonical_arguments(operation, {"calendar_id": match[1] or match[2]})
        if operation == EVENTS_LIST and (match := _EVENTS.fullmatch(text)) is not None:
            args = {"calendar_id": match[1] or match[2], "start_at": match[3], "end_at": match[4]}
            if match[5] is not None:
                args["max_results"] = int(match[5])
            return canonical_arguments(operation, args)
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _MASK.sub("calendar ID ", text) if type(text) is str else ""


def _operation(args):
    return CALENDAR_GET if type(args) is dict and set(args) == {"calendar_id"} else EVENTS_LIST


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(_operation(args), args)["calendar_id"]
        return (
            type(grant) is OutlookCalendarGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected in admitted_calendars(grant.calendar_ids)
        )
    except ProviderError:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        operation = _operation(args)
        selected = canonical_arguments(operation, args)
        if not (
            data.get("calendar_id") == selected["calendar_id"]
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
        _receipt_counts(operation, selected, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    if operation == CALENDAR_GET:
        return "Please confirm one exact admitted Outlook Calendar ID for its metadata."
    return "Please confirm one exact admitted Outlook Calendar ID and both start and end timestamps with UTC offsets, including seconds, within 31 days. You can specify a limit from 1 to 50 events."


CLARIFY = "Would you like Outlook Calendar metadata or a bounded first page of events from an exact admitted calendar ID and explicit offset time window?"
NOT_ADMITTED = "That calendar isn't available under your separate saved Outlook Calendar read authorization."
