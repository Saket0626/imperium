"""Exact owner-confirmed GitLab project path; no guessed project or query."""

import re
from .contracts import ProviderError
from .gitlab_provider import (
    PROJECT_GET,
    ISSUES_LIST,
    NAMESPACE,
    SCOPES,
    GitLabGrant,
    canonical_arguments,
    admitted_projects,
    _admitted,
    _receipt_counts,
    _PATH_PATTERN,
)

_LITERAL = rf"(?:\"({_PATH_PATTERN})\"|({_PATH_PATTERN}))"
_PREFIX = r"(?i:(?:read|check|show)\s+(?:my\s+)?gitlab\s+"
_META = re.compile(_PREFIX + r"project\s+metadata\s+for\s+project\s+path\s+)" + _LITERAL + r"\.?", re.ASCII)
_LIST = re.compile(
    _PREFIX
    + r"(?:issues|issue\s+metadata)\s+from\s+project\s+path\s+)"
    + _LITERAL
    + r"(?:(?i:\s+limit\s+)([0-9]{1,2}))?\.?",
    re.ASCII,
)
_MASK = re.compile(
    r"(?i:\bproject\s+path\s+)(?:\""
    + _PATH_PATTERN
    + r"\"|"
    + _PATH_PATTERN
    + r")(?![A-Za-z0-9_:/%=-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or type(operation) is not str:
        return None
    match = _META if operation == PROJECT_GET else _LIST if operation == ISSUES_LIST else None
    if match is None or (m := match.fullmatch(text.strip())) is None:
        return None
    args = {"project_path": m[1] or m[2]}
    if operation == ISSUES_LIST and m[3] is not None:
        args["max_results"] = int(m[3])
    try:
        return canonical_arguments(operation, args)
    except (ProviderError, ValueError):
        return None


def mask_literals(text):
    return _MASK.sub("project path ", text) if type(text) is str else ""


def _operation(args):
    return PROJECT_GET if type(args) is dict and set(args) == {"project_path"} else ISSUES_LIST


def matches_admitted(grant, args):
    try:
        return (
            type(grant) is GitLabGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and _admitted(grant, canonical_arguments(_operation(args), args))
        )
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError):
        return False


def receipt_matches(grant, args, data):
    if not matches_admitted(grant, args) or type(data) is not dict:
        return False
    try:
        if not (
            data.get("account_id") == grant.account_id
            and data.get("gitlab_subject") == grant.subject
            and data.get("client_id") == grant.client_id
            and data.get("project_id") == admitted_projects(grant.projects)[args["project_path"]]
            and data.get("connection_revision") == grant.revision
            and data.get("admission_epoch") == grant.account_epoch
            and data.get("account_epoch") == grant.account_epoch
        ):
            return False
        _receipt_counts(_operation(args), args, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    if operation == PROJECT_GET:
        return "Please confirm one exact admitted GitLab project path for metadata."
    return "Please confirm one exact admitted GitLab project path, optionally with a first-page limit of 1 to 25 ordinary nonconfidential issues."


CLARIFY = "Would you like metadata for an exact admitted GitLab project, or one bounded first page of its ordinary nonconfidential issue metadata?"
NOT_ADMITTED = "That project is not available under your separate saved GitLab read authorization."
