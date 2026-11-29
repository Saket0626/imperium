"""Exact owner literal binding for independent Outlook Contacts metadata."""

import re
from .contracts import ProviderError
from .outlook_contacts_provider import (
    CONTACT_GET,
    NAMESPACE,
    SCOPES,
    OutlookContactsGrant,
    admitted_ids,
    canonical_arguments,
    _receipt_counts,
)

_ID = r"[A-Za-z0-9_+/-]{1,510}={0,2}"
_LITERAL = rf'(?:"({_ID})"|({_ID}))'
_META = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?outlook\s+contacts?\s+(?:contact\s+)?metadata\s+for\s+contact\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_MASK = re.compile(
    r'(?i:\bcontact\s+id\s+)(?:"' + _ID + r'"|' + _ID + r")(?![A-Za-z0-9_+/=:%-]|\.[A-Za-z0-9_.])", re.ASCII
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or operation != CONTACT_GET:
        return None
    try:
        if (match := _META.fullmatch(text.strip())) is not None:
            return canonical_arguments(operation, {"contact_id": match[1] or match[2]})
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _MASK.sub("contact ID ", text) if type(text) is str else ""


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(CONTACT_GET, args)["contact_id"]
        return (
            type(grant) is OutlookContactsGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected in admitted_ids(grant.contact_ids)
        )
    except ProviderError:
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        selected = canonical_arguments(CONTACT_GET, args)
        if not (
            data.get("contact_id") == selected["contact_id"]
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
        _receipt_counts(CONTACT_GET, selected, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    return "Please confirm one exact admitted Outlook contact ID for its basic name, company and job title metadata."


CLARIFY = "Would you like me to read basic metadata of one exact admitted Outlook contact ID? Email addresses and phone numbers are not available through this metadata read."
NOT_ADMITTED = "That contact is not available under your separate saved Outlook Contacts read authorization."
