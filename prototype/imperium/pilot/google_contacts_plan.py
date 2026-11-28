"""Exact owner literal proof for one admitted Google Contacts resource read."""

import re

from .contracts import ProviderError
from .google_contacts_provider import (
    CONTACT_GET,
    NAMESPACE,
    SCOPES,
    ContactsGrant,
    admitted_contacts,
    canonical_arguments,
    _receipt_counts,
)


# Words may be case-insensitive; the server-assigned opaque resource is not.
_READ = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?google\s+contacts?\s+resource(?:\s+name)?\s+)"
    r"(?:\"(people/c[A-Za-z0-9_-]{1,255})\"|(people/c[A-Za-z0-9_-]{1,255}))\.?",
    re.ASCII,
)
_LITERAL = re.compile(
    r"(?<![A-Za-z0-9_/:@.-])people/c[A-Za-z0-9_-]{1,255}(?![A-Za-z0-9_/:@-]|\.[A-Za-z0-9_.])", re.ASCII
)
_REQUEST = re.compile(
    r"^(?:(?:please\s+|can you\s+|could you\s+|would you\s+))?(?:read|check|show(?: me)?)\s+(?:my\s+)?google\s+contacts?\b",
    re.IGNORECASE | re.ASCII,
)


def explicit_request(text):
    """Narrow direct request even when the independent provider is unavailable."""
    return type(text) is str and len(text) <= 1000 and _REQUEST.match(text.strip()) is not None


def exact_arguments(text, operation):
    if (
        operation != CONTACT_GET
        or type(text) is not str
        or len(text) > 1000
        or (match := _READ.fullmatch(text.strip())) is None
    ):
        return None
    try:
        return canonical_arguments(operation, {"resource_name": match[1] or match[2]})
    except ProviderError:
        return None


def mask_literals(text):
    return _LITERAL.sub(" ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(CONTACT_GET, args)["resource_name"]
        return (
            type(grant) is ContactsGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected in admitted_contacts(grant.contacts)
        )
    except ProviderError:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        selected = canonical_arguments(CONTACT_GET, args)["resource_name"]
        if not (
            data.get("resource_name") == selected
            and data.get("contact_source_id") == admitted_contacts(grant.contacts)[selected]
            and data.get("account_id") == grant.account_id
            and data.get("google_subject") == grant.subject
            and data.get("grant_namespace") == NAMESPACE
            and type(data.get("connection_revision")) is int
            and data["connection_revision"] == grant.revision
            and type(data.get("admission_epoch")) is int
            and data["admission_epoch"] == grant.account_epoch
            and type(data.get("account_epoch")) is int
            and data["account_epoch"] == grant.account_epoch
        ):
            return False
        _receipt_counts(data, selected)
        return True
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    return "Please confirm one exact admitted Google Contacts resource name, not a display name, email address or link."


CLARIFY = "Which exact saved Google Contacts resource name should I read? I can't select a recipient from a name alone."
NOT_ADMITTED = (
    "That exact contact isn't available under your separate saved Google Contacts read authorization."
)
