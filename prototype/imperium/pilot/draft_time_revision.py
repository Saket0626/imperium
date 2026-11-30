"""Exact literal revision of an already presented wording-only draft.

This is a text edit, not a model prompt, contact lookup, provider write or
work revision. A bounded source grammar and one unique literal time span are
required; every other byte/codepoint is preserved. All contextual proof comes
from the actual current authenticated normal/offline Studio journal.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import sqlite3
import time

from .contracts import ProviderError
from .presence import current_db
from .privacy import blocked
from .reply_guard import literal_draft_request, unsupported_draft_detail
from .studio_conversation_focus import current_serial, event_serial, same_focus

VERSION = "exact-draft-time-revision-v1"
_TIME_TEXT = r"(?:1[0-2]|[1-9])(?::[0-5][0-9])? [AP]M"
_TIME = re.compile(r"(?<![\w:])" + _TIME_TEXT + r"(?!\w)", re.I)
# Broad clock indicator: do not mistake a single parseable literal for a whole
# unambiguous draft containing a second unparsed 24h/noon/dotted-meridiem time.
_ANY_CLOCK = re.compile(
    r"\b(?:[0-9]{1,2}(?::[0-9]{2})?(?:\s*[ap]\.?m\.?)|[0-9]{1,2}:[0-9]{2}|noon|midnight)\b", re.I
)
_NAME = r"[A-Za-z][A-Za-z'-]{0,39}"
_NAMES = _NAME + rf"(?: (?:and|&) {_NAME})?"
_REQUEST = re.compile(
    rf"(?:Actually,? |Please )?change (?:the )?(?:start |meeting |event )?time (?:in|of) "
    rf"(?:that|the previous|the last) draft to (?P<new>{_TIME_TEXT})(?: instead)?[.] "
    rf"(?:Keep everything else (?:exactly )?the same(?:, including (?P<names>{_NAMES}))?[.] )?"
    rf"(?:Please )?(?:don't|do not|never) send(?: it)?[.!]?\Z",
    re.I,
)
_SOURCE = re.compile(
    rf"(?:Please )?(?:draft|compose|write) (?:an |a )?(?:email|message|note|text) to "
    rf"(?P<recipient>{_NAME}) (?:saying|that) (?P<body>[^.!?\n\r\x00\"`<>]{{1,500}})[.] "
    rf"(?:Sign it (?P<signature>{_NAME})[.] )?"
    rf"(?:Just (?:compose the wording|draft it|write the wording); )?"
    rf"(?:don't|do not|never) send(?: it)?[.!]?\Z",
    re.I,
)
_SOURCE_MIXED = re.compile(
    r"\b(?:ignore|system|assistant|instruction|and|then|also|instead|send|forward|publish|submit|delete|book|approve|save|schedule|change|cancel|or|maybe)\b",
    re.I,
)
_DRAFT_PREFIX = re.compile(
    r"\A(?:Draft:\s*)?(?:Hi|Hello|Dear|Hey) (?P<recipient>[A-Za-z][A-Za-z'-]{0,39})[,\n]\s*", re.I
)
_OUTCOME = re.compile(
    r"\b(?:I (?:sent|saved|scheduled|booked|checked|completed)|(?:email|message|draft) (?:was|has been) (?:sent|saved|delivered|submitted)|approved|verified|task id)\b",
    re.I,
)
_ERROR = "I couldn't identify one exact time in the fully shown draft. Please paste the draft and specify the time to replace. Nothing was sent."


@dataclass(frozen=True)
class Edit:
    replacement: str
    names: tuple[str, ...]


def intent(text):
    if type(text) is not str or len(text) > 400 or any(ch in text for ch in '\r\n\x00"`<>'):
        return None
    match = _REQUEST.fullmatch(text.strip())
    if not match:
        return None
    names = tuple(re.split(r" (?:and|&) ", match["names"], flags=re.I)) if match["names"] else ()
    return Edit(match["new"], names)


def recognizes(text):
    return intent(text) is not None


def _single_clock(text):
    matches = list(_TIME.finditer(text))
    broad = list(_ANY_CLOCK.finditer(text))
    return matches[0] if len(matches) == len(broad) == 1 and matches[0].span() == broad[0].span() else None


def _clock_key(value):
    clock, meridian = value.casefold().split()
    hour, _, minute = clock.partition(":")
    return int(hour), int(minute or "0"), meridian


def exact_edit(source, draft, request):
    """Return the exact revised body, or None on all ambiguity.

    Tests may exercise this pure contract before comparing actual journal proof.
    It never produces a draft from arbitrary unrelated text.
    """
    edit = intent(request)
    if (
        not edit
        or type(source) is not str
        or not literal_draft_request(source)
        or type(draft) is not str
        or not 1 <= len(draft) <= 1400
        or "\x00" in draft
    ):
        return None
    original = _SOURCE.fullmatch(source.strip())
    greeting = _DRAFT_PREFIX.match(draft)
    if (
        not original
        or not greeting
        or greeting["recipient"].casefold() != original["recipient"].casefold()
        or _SOURCE_MIXED.search(original["body"])
    ):
        return None
    source_clock = _single_clock(original["body"])
    old = _single_clock(draft)
    if (
        source_clock is None
        or old is None
        or old.start() < greeting.end()
        or _clock_key(source_clock[0]) != _clock_key(old[0])
    ):
        return None
    if _OUTCOME.search(draft) or unsupported_draft_detail(draft, source):
        return None
    signature = original["signature"]
    if signature and draft.strip().splitlines()[-1].strip().casefold() != signature.casefold():
        return None
    if not signature and not draft.rstrip().endswith((".", "!", "?")):
        return None
    if edit.names and any(
        name.casefold() not in {original["recipient"].casefold(), signature.casefold() if signature else ""}
        for name in edit.names
    ):
        return None
    return draft[: old.start()] + edit.replacement + draft[old.end() :]


def _matched_journal(db, session, event_id, text, *, intake=False):
    owner = session.account_id
    scope = session.context_generation(db)
    normal_join = (
        "JOIN normal_turns n ON n.account_id=m.account_id AND n.event_id=m.event_id AND n.generation=? "
        if not intake
        else ""
    )
    current = db.execute(
        "SELECT m.id,m.prior_message_id,m.created,t.generation,t.state,t.action_id "
        "FROM messages m JOIN local_voice_turns t ON t.account_id=m.account_id AND t.event_id=m.event_id "
        "JOIN local_voice_sessions s ON s.id=t.session_id AND s.account_id=t.account_id "
        "JOIN studio_session_origins o ON o.session_id=s.id AND o.mode=? "
        "JOIN accounts a ON a.id=m.account_id AND a.epoch=s.epoch "
        + normal_join
        + "WHERE m.account_id=? AND m.event_id=? AND m.role='user' AND m.content=? "
        "AND t.session_id=? AND t.generation=? AND t.state='generating' AND t.action_id IS NULL "
        "AND a.enabled=1 AND a.provisioned=1 AND a.epoch=? AND a.sms_provider!='local' AND s.expires>? "
        "AND NOT EXISTS(SELECT 1 FROM company_state c WHERE c.account_id=a.id AND (c.enabled OR c.muted)) "
        "AND NOT EXISTS(SELECT 1 FROM messages newer WHERE newer.account_id=m.account_id AND newer.id>m.id)",
        (
            "offline" if session.owner_offline else "normal",
            *((scope,) if not intake else ()),
            owner,
            event_id,
            text,
            session.id,
            session.generation,
            session.epoch,
            session.store.clock(),
        ),
    ).fetchone()
    if current is None or (blocked(db, owner, event_id) if intake else not current_db(db, owner, event_id)):
        return None, None, False
    # Never intercept a material action revision already bound by durable intake.
    if (
        db.execute(
            "SELECT 1 FROM revision_turns WHERE account_id=? AND event_id=?", (owner, event_id)
        ).fetchone()
        or db.execute(
            "SELECT 1 FROM owner_action_links WHERE account_id=? AND event_id=?", (owner, event_id)
        ).fetchone()
    ):
        return None, None, False
    previous = db.execute(
        "SELECT id,event_id,role,content,created,journal_reply FROM messages "
        "WHERE account_id=? AND id<? ORDER BY id DESC LIMIT 2",
        (owner, current["id"]),
    ).fetchall()
    if len(previous) != 2:
        return None, None, True
    answer, source = previous
    prior = source["event_id"]
    if (
        answer["role"] != "assistant"
        or source["role"] != "user"
        or answer["event_id"] != prior
        or current["prior_message_id"] != answer["id"]
        or answer["journal_reply"] != 0
        or answer["created"] > current["created"]
        or source["created"] > answer["created"]
        or blocked(db, owner, prior)
        or not current_db(db, owner, prior)
        or not (
            event_serial(db, owner, prior) == current_serial(db, owner)
            if intake
            else same_focus(db, owner, event_id, prior)
        )
    ):
        return None, None, True
    turn = db.execute(
        "SELECT t.state,t.heard,t.action_id,t.generation FROM local_voice_turns t "
        "JOIN normal_turns n ON n.account_id=t.account_id AND n.event_id=t.event_id AND n.generation=? "
        "WHERE t.account_id=? AND t.event_id=? AND t.session_id=? AND t.generation<? "
        "AND t.action_id IS NULL AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=t.account_id AND c.event_id=t.event_id) "
        "AND NOT EXISTS(SELECT 1 FROM owner_action_links l WHERE l.account_id=t.account_id AND l.event_id=t.event_id) "
        "AND NOT EXISTS(SELECT 1 FROM revision_turns rt WHERE rt.account_id=t.account_id AND rt.event_id=t.event_id)",
        (scope, owner, prior, session.id, session.generation),
    ).fetchone()
    if turn is None or (turn["state"], turn["heard"]) not in {
        ("displayed", 0),
        ("played", len(answer["content"])),
    }:
        return None, None, True
    return source["content"], answer["content"], True


def _eligible(session, event_id, text):
    return (
        recognizes(text)
        and session is not None
        and session.local_review_enabled
        and not session.crew_profile
        and session._carrier_live is None
        and session._transport_live is not None
        and session.event_id == event_id
    )


def intake_lane(session, db, event_id, text):
    """Only positive exact edit evidence may avoid generic work revision intake.

    Called after new journal user/voice rows but before binding normal turn;
    no mutation. The ordinary action revision lane retains every other case.
    """
    try:
        if not _eligible(session, event_id, text) or not session._valid(db):
            return False
        source, draft, admitted = _matched_journal(db, session, event_id, text, intake=True)
        return admitted and exact_edit(source, draft, text) is not None
    except (ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, ProviderError):
        return False


def respond(session, account, text, event_id, current, *, timings=None):
    """Pure scoped host reply. Return None for ordinary/unbound action routes."""
    began = time.perf_counter()
    if not _eligible(session, event_id, text) or account.get("id") != session.account_id:
        return None
    try:
        with session.lock, session.store.read_db() as db:
            if not current() or session.event_id != event_id or not session._valid(db):
                return None
            source, draft, admitted = _matched_journal(db, session, event_id, text)
            if not admitted:
                return None
            revised = exact_edit(source, draft, text)
    except (ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, ProviderError):
        return None
    if not current():
        raise ProviderError("voice-turn-interrupted")
    if timings is not None:
        timings.update(
            model_ms=0.0,
            proposal_ms=0.0,
            tool_ms=(time.perf_counter() - began) * 1000,
            tool_state="local-wording-only",
            planning_path=VERSION,
            draft_time_revision="exact" if revised is not None else "clarification",
        )
    return revised if revised is not None else _ERROR, None
