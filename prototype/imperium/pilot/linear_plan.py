"""Exact owner literal proof for admitted Linear project reads."""

import re
from .contracts import ProviderError
from .linear_provider import (
    PROJECT_GET,
    ISSUES_LIST,
    NAMESPACE,
    SCOPES,
    LinearGrant,
    admitted_projects,
    canonical_arguments,
    _receipt_counts,
    _UUID_PATTERN,
)

_LITERAL = rf'(?:"({_UUID_PATTERN})"|({_UUID_PATTERN}))'
_META = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?linear\s+(?:project\s+)?metadata\s+for\s+project\s+(?:id|uuid)\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_LIST = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?linear\s+(?:issues?|issue\s+metadata)\s+from\s+project\s+(?:id|uuid)\s+)"
    + _LITERAL
    + r"(?:(?i:\s+limit\s+)([0-9]{1,2}))?\.?",
    re.ASCII,
)
_MASK = re.compile(
    r"(?i:\bproject\s+(?:id|uuid)\s+)(?:\""
    + _UUID_PATTERN
    + r"\"|"
    + _UUID_PATTERN
    + r")(?![A-Za-z0-9_:/%=-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or type(operation) is not str:
        return None
    text = text.strip()
    try:
        if operation == PROJECT_GET and (match := _META.fullmatch(text)) is not None:
            return canonical_arguments(operation, {"project_id": match[1] or match[2]})
        if operation == ISSUES_LIST and (match := _LIST.fullmatch(text)) is not None:
            args = {"project_id": match[1] or match[2]}
            if match[3] is not None:
                args["max_results"] = int(match[3])
            return canonical_arguments(operation, args)
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _MASK.sub("project ID ", text) if type(text) is str else ""


def _operation(args):
    return PROJECT_GET if type(args) is dict and set(args) == {"project_id"} else ISSUES_LIST


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(_operation(args), args)["project_id"]
        return (
            type(grant) is LinearGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and grant.actor == "user"
            and selected in admitted_projects(grant.project_ids)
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
            data.get("project_id") == selected["project_id"]
            and data.get("account_id") == grant.account_id
            and data.get("linear_subject") == grant.subject
            and data.get("linear_organization_id") == grant.organization_id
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
    if operation == PROJECT_GET:
        return "Please confirm one exact admitted Linear project UUID for its metadata."
    return "Please confirm one exact admitted Linear project UUID, optionally with a limit from 1 to 25 issues. Only a bounded metadata page is available."


CLARIFY = "Would you like Linear project metadata or a bounded page of Linear issue metadata from one exact admitted project UUID?"
NOT_ADMITTED = "That project is not available under your separate saved Linear read authorization."
