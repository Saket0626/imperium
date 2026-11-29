"""One ephemeral, exact date clarification for an inert Google Tasks draft.

No store access, provider call, proposal, permission, model invocation or
execution here. The host supplies current authenticated owner/journal pins,
verifies the previous question was actually presented, and takes/removes the
one-use pending value *before* trying to resolve it. Only the original verified
owner utterance and the independently resolved date may feed wording composition.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone as utc_zone
from hashlib import sha256
import math
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import tasks_draft
from .contracts import ProviderError
from .google_tasks_provider import _literal


VERSION = "tasks-draft-date-followup-v1"
LIFETIME_SECONDS = 120
_SESSION = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_REQUEST = re.compile(r"[a-f0-9]{24}\Z", re.ASCII)
_DIGEST = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_PREFIX = r"(?:(?:actually|sorry|no),?\s+)?(?:please\s+)?"
_SUFFIX = r"(?:,?\s+please)?[.!]?"
_SET = r"(?:(?:use|set|make|change)\s+(?:(?:it|the\s+date|the\s+due\s+date)\s+)?(?:(?:to|for)\s+)?)?"
_DATE = re.compile(
    _PREFIX
    + _SET
    + r"(?:(?:due(?:\s+on)?|on|for|by)\s+)?(?P<token>[0-9]{4}-[0-9]{2}-[0-9]{2}|today|tomorrow)"
    + _SUFFIX
    + r"\Z",
    re.I,
)
_NO_DATE = re.compile(
    _PREFIX
    + r"(?:(?:no|without\s+(?:a|the))\s+(?:due\s+)?date|leave\s+(?:it\s+undated|(?:the\s+)?(?:due\s+)?date\s+blank)|remove\s+(?:the\s+)?due\s+date)"
    + _SUFFIX
    + r"\Z",
    re.I,
)


def _aware_now(now, timezone):
    if type(now) is not str or type(timezone) is not str:
        raise ValueError()
    moment = datetime.fromisoformat(now)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError()
    return moment.astimezone(ZoneInfo(timezone))


def parse_answer(text, *, now, timezone):
    """The entire owner answer must be a single supported date or no date."""
    if type(text) is not str or not 1 <= len(text) <= 128:
        return None
    try:
        _literal(text, 128)
        local = _aware_now(now, timezone)
        answer = text.strip()
        if _NO_DATE.fullmatch(answer):
            return tasks_draft.Intent("none", None)
        matched = _DATE.fullmatch(answer)
        if not matched:
            return None
        token = matched["token"].lower()
        if token in {"today", "tomorrow"}:
            day = local.date() + timedelta(days=token == "tomorrow")
        else:
            day = date.fromisoformat(token)
            if day.isoformat() != token:
                return None
        return tasks_draft.Intent("resolved", day.isoformat())
    except (ProviderError, ValueError, TypeError, OverflowError, ZoneInfoNotFoundError):
        return None


def matches_answer(text):
    """Recognize a closed date reply even if its date is invalid or expired."""
    return (
        type(text) is str
        and 1 <= len(text) <= 128
        and bool(_DATE.fullmatch(text.strip()) or _NO_DATE.fullmatch(text.strip()))
    )


def _integer(value, minimum=0):
    return type(value) is int and value >= minimum


def _timestamp(value):
    return type(value) in (float, int) and 0 <= value <= 253402300799 and math.isfinite(value)


def _iso(value):
    if not _timestamp(value):
        raise ValueError()
    return datetime.fromtimestamp(value, utc_zone.utc).isoformat()


def _matches(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _event(session_id, generation):
    return f"local-voice:{session_id}:{generation}"


def _hash(text):
    return sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Pending:
    account_id: str
    session_id: str
    account_epoch: int
    scope: int
    generation: int
    event_id: str
    request_id: str
    original_digest: str
    timezone: str
    grant_revision: int
    admission_epoch: int
    created_at: float
    expires_at: float


def _valid(pending):
    if (
        type(pending) is not Pending
        or type(pending.account_id) is not str
        or not 1 <= len(pending.account_id) <= 128
        or not _matches(_SESSION, pending.session_id)
        or not _integer(pending.account_epoch)
        or not _integer(pending.scope)
        or not _integer(pending.generation, 1)
        or pending.event_id != _event(pending.session_id, pending.generation)
        or not _matches(_REQUEST, pending.request_id)
        or not _matches(_DIGEST, pending.original_digest)
        or not _integer(pending.grant_revision, 1)
        or not _integer(pending.admission_epoch)
        or not _timestamp(pending.created_at)
        or not _timestamp(pending.expires_at)
        or not 0 < pending.expires_at - pending.created_at <= LIFETIME_SECONDS
    ):
        return False
    try:
        _literal(pending.account_id, 128)
        _aware_now(_iso(pending.created_at), pending.timezone)
        return True
    except (ProviderError, ValueError, TypeError, OverflowError, OSError, ZoneInfoNotFoundError):
        return False


def capture(
    *,
    account_id,
    session_id,
    account_epoch,
    scope,
    generation,
    event_id,
    request_id,
    original_text,
    original_created_at,
    timezone,
    grant_revision,
    admission_epoch,
    now,
):
    """Capture only a genuine original ambiguous-date draft at the host boundary."""
    try:
        if not _timestamp(now) or not _timestamp(original_created_at) or original_created_at > now:
            return None
        original_intent = tasks_draft.select(original_text, now=_iso(original_created_at), timezone=timezone)
        if original_intent != tasks_draft.Intent("clarify", None):
            return None
        pending = Pending(
            account_id,
            session_id,
            account_epoch,
            scope,
            generation,
            event_id,
            request_id,
            _hash(original_text),
            timezone,
            grant_revision,
            admission_epoch,
            now,
            now + LIFETIME_SECONDS,
        )
        return pending if _valid(pending) else None
    except (ValueError, TypeError, OverflowError, OSError, UnicodeError):
        return None


def resolve(
    pending,
    answer,
    *,
    account_id,
    session_id,
    account_epoch,
    scope,
    generation,
    previous_event_id,
    previous_request_id,
    event_id,
    request_id,
    original_text,
    timezone,
    grant_revision,
    admission_epoch,
    answer_created_at,
    now,
    question_presented,
):
    """Resolve only the direct current successor to the exact presented question.

    A caller must independently prove account/session/authorization, original
    and answer message ownership/provenance, and complete prior question
    presentation. It must atomically pop the ephemeral Pending before calling.
    This pure helper intentionally does not implement replay storage.
    """
    if (
        not _valid(pending)
        or question_presented is not True
        or account_id != pending.account_id
        or session_id != pending.session_id
        or not _integer(account_epoch)
        or account_epoch != pending.account_epoch
        or not _integer(scope)
        or scope != pending.scope
        or not _integer(generation, 1)
        or generation != pending.generation + 1
        or previous_event_id != pending.event_id
        or previous_request_id != pending.request_id
        or event_id != _event(session_id, generation)
        or not _matches(_REQUEST, request_id)
        or request_id == pending.request_id
        or timezone != pending.timezone
        or not _integer(grant_revision, 1)
        or grant_revision != pending.grant_revision
        or not _integer(admission_epoch)
        or admission_epoch != pending.admission_epoch
        or not _timestamp(answer_created_at)
        or not _timestamp(now)
        or not pending.created_at <= answer_created_at <= now < pending.expires_at
        or type(original_text) is not str
    ):
        return None
    try:
        if _hash(original_text) != pending.original_digest:
            return None
        return parse_answer(answer, now=_iso(answer_created_at), timezone=pending.timezone)
    except (ValueError, OverflowError, OSError, UnicodeError):
        return None
