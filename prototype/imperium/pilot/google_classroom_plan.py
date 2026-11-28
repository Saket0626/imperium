"""Exact owner literal proof for admitted GoogleClassroom course reads."""

import re
from .contracts import ProviderError
from .google_classroom_provider import (
    COURSE_GET,
    COURSEWORK_LIST,
    NAMESPACE,
    SCOPES,
    GoogleClassroomGrant,
    admitted_ids,
    canonical_arguments,
    _receipt_counts,
    _ID_PATTERN,
)

_LITERAL = rf'(?:"({_ID_PATTERN})"|({_ID_PATTERN}))'
_META = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?google\s+classroom\s+(?:course\s+)?metadata\s+for\s+course\s+id\s+)"
    + _LITERAL
    + r"\.?",
    re.ASCII,
)
_LIST = re.compile(
    r"(?i:(?:read|check|show)\s+(?:my\s+)?google\s+classroom\s+(?:coursework|coursework\s+metadata)\s+from\s+course\s+id\s+)"
    + _LITERAL
    + r"(?:(?i:\s+limit\s+)([0-9]{1,2}))?\.?",
    re.ASCII,
)
_MASK = re.compile(
    r'(?i:\bcourse\s+id\s+)(?:"'
    + _ID_PATTERN
    + r'"|'
    + _ID_PATTERN
    + r")(?![A-Za-z0-9_:/%=-]|\.[A-Za-z0-9_.])",
    re.ASCII,
)


def exact_arguments(text, operation):
    if type(text) is not str or len(text) > 1200 or type(operation) is not str:
        return None
    text = text.strip()
    try:
        if operation == COURSE_GET and (match := _META.fullmatch(text)) is not None:
            return canonical_arguments(operation, {"course_id": match[1] or match[2]})
        if operation == COURSEWORK_LIST and (match := _LIST.fullmatch(text)) is not None:
            args = {"course_id": match[1] or match[2]}
            if match[3] is not None:
                args["max_results"] = int(match[3])
            return canonical_arguments(operation, args)
    except (ProviderError, ValueError):
        return None
    return None


def mask_literals(text):
    return _MASK.sub("course ID ", text) if type(text) is str else ""


def _operation(args):
    return COURSE_GET if type(args) is dict and set(args) == {"course_id"} else COURSEWORK_LIST


def matches_admitted(grant, args):
    try:
        selected = canonical_arguments(_operation(args), args)["course_id"]
        return (
            type(grant) is GoogleClassroomGrant
            and grant.namespace == NAMESPACE
            and type(grant.scopes) is frozenset
            and grant.scopes == SCOPES
            and selected in admitted_ids(grant.course_ids)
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
            data.get("course_id") == selected["course_id"]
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
        _receipt_counts(operation, selected, data)
        return True
    except (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def details_reply(operation):
    if operation == COURSE_GET:
        return "Please confirm one exact admitted active Google Classroom course ID for its metadata."
    return "Please confirm one exact admitted active Google Classroom course ID, optionally with a limit of 1 to 25 published coursework items. No grades or submission status."


CLARIFY = "Would you like metadata for an exact admitted active Google Classroom course or a bounded first page of its published coursework metadata?"
NOT_ADMITTED = (
    "That course is not available under your separate saved Google Classroom student read authorization."
)
