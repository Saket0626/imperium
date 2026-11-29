"""Exact source selection and owner-only date correction review projection."""

import re

from .contracts import ProviderError
from .google_tasks_reschedule_provider import (
    RESCHEDULE,
    ReschedulePreview,
    _source_value,
    _etag,
    canonical_arguments,
    _ERR,
)


_LITERAL = re.compile(
    r'(?i:Reschedule verified Google Tasks action) "([a-f0-9]{32})" (?i:to) ([0-9]{4}-[0-9]{2}-[0-9]{2})\.?',
    re.ASCII,
)
_MASK = re.compile(r'(?i:\bGoogle Tasks action) "?[a-f0-9]{32}"?(?![A-Za-z0-9_-])', re.ASCII)


def exact_arguments(text, operation):
    """No title/alias inference; caller still requires marked Studio owner review."""
    if type(text) is not str or len(text) > 180 or operation != RESCHEDULE:
        return None
    match = _LITERAL.fullmatch(text.strip())
    if match is None:
        return None
    try:
        return canonical_arguments(operation, {"source_operation_id": match[1], "new_due_date": match[2]})
    except ProviderError:
        return None


def mask_literals(text):
    return _MASK.sub("verified Google Tasks action", text) if type(text) is str else ""


def review_view(preview):
    """Display-only, exact owner-authored task and new date; no provider ID/ETag."""
    try:
        if type(preview) is not ReschedulePreview:
            raise ValueError()
        source = _source_value(preview.source, preview.source.account_id, preview.args["source_operation_id"])
        canonical_arguments(RESCHEDULE, preview.args)
        _etag(preview.expected_etag)
        if source.original_due_date == preview.new_due_date:
            raise ValueError()
        return {
            "source_operation_id": source.source_operation_id,
            "title": source.original_title,
            "previous_scheduled_date": source.original_due_date,
            "new_scheduled_date": preview.new_due_date,
            "review_id": preview.review_id,
            "review_digest": preview.digest,
            "expires_at": preview.expires_at,
            "date_only": True,
            "status_unchanged": "needsAction",
            "additional_mutation": False,
        }
    except _ERR:
        return None


CLARIFY = "Choose an exact previously verified Google Tasks creation in Activity, and confirm a new scheduled date (YYYY-MM-DD, not a time)."
