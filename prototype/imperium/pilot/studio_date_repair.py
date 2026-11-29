"""An explicit, narrow local Studio calendar date self-correction cue.

Raw speech remains the authenticated message. This parser never chooses a
date, action, target, approval, or outcome; only existing revision machinery
may consume the derived clause after positive origin and immediate-link proof.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re


_WEEKDAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
_MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
_DATE = rf"(?:{_WEEKDAY}\s+)?(?:[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}|{_MONTH}\s+[0-9]{{1,2}}(?:st|nd|rd|th)?[,]?\s+[0-9]{{4}})"
_SAME_TIME = r"(?:,\s*|\s+)(?:(?:at\s+(?:the\s+)?)?same time|keep (?:the )?time)(?:\s+and (?:keep )?all other details)?[.!?]?"
_CUE = re.compile(
    rf"(?i)^(?:(?:no|wait|hold on)[,\s.!?—–-]+)?i meant\s+(?P<clause>(?:on\s+)?{_DATE}{_SAME_TIME})$"
)
_EVENT = re.compile(r"local-voice:(?P<session>[a-f0-9]{32}):(?P<generation>[1-9][0-9]{0,14})")


@dataclass(frozen=True)
class DateRepair:
    clause: str

    @property
    def canonical(self):
        # Existing parser receives only this interpretation in memory. The
        # original user row and its fingerprint remain exactly untouched.
        return "Actually, " + self.clause


def parse(text):
    if type(text) is not str or not 1 <= len(text) <= 180 or any(char in text for char in '"`\r\n\t\x00;'):
        return None
    match = _CUE.fullmatch(text.strip())
    return DateRepair(match["clause"]) if match else None


def _tables(db):
    return (
        db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('local_voice_sessions','studio_session_origins','local_voice_turns')"
        ).fetchone()[0]
        == 3
    )


def marked_origin(db, account_id, epoch, event_id, *, live_at=None, persisted=False):
    """Positive normal Studio provenance, not a claimed source in text.

    During the exact transactional intake the host-generated event includes
    the session id before its turn row is written. Later planning/reconcile
    requires the actual persisted event row with the same session, owner,
    epoch and generation. An expired session does not erase that provenance.
    """
    if type(event_id) is not str or (match := _EVENT.fullmatch(event_id)) is None or not _tables(db):
        return False
    if live_at is not None and (type(live_at) not in {int, float} or not math.isfinite(live_at)):
        return False
    parameters = [match["session"], account_id, epoch]
    query = (
        "SELECT 1 FROM local_voice_sessions s JOIN studio_session_origins o ON o.session_id=s.id "
        "WHERE s.id=? AND s.account_id=? AND s.epoch=? AND o.mode='normal'"
    )
    if live_at is not None:
        query += " AND s.expires>?"
        parameters.append(live_at)
    if persisted:
        query += (
            " AND EXISTS(SELECT 1 FROM local_voice_turns t WHERE t.session_id=s.id AND t.account_id=s.account_id "
            "AND t.event_id=? AND t.generation=?)"
        )
        parameters.extend((event_id, int(match["generation"])))
    return db.execute(query, parameters).fetchone() is not None


def admit(db, account_id, epoch, event_id, previous_event, text, now):
    """Require the immediate same-focus Calendar work link at owner intake.

    The caller must first use the existing authenticated message insert and
    same-focus previous list. No fallback to older/ambiguous action links.
    Existing revision logic rechecks privacy, target and stage, including
    reconciliation rather than claiming a dispatched operation was cancelled.
    """
    candidate = parse(text)
    if (
        candidate is None
        or type(previous_event) is not str
        or not marked_origin(db, account_id, epoch, event_id, live_at=now)
    ):
        return None
    current = db.execute(
        "SELECT id,content,created,prior_message_id FROM messages WHERE account_id=? AND event_id=? AND role='user'",
        (account_id, event_id),
    ).fetchone()
    if current is None or current["content"] != text:
        return None
    boundary = current["prior_message_id"] if current["prior_message_id"] is not None else current["id"] - 1
    prior = db.execute(
        "SELECT event_id FROM messages WHERE account_id=? AND role='user' AND id<=? AND created>=? ORDER BY id DESC LIMIT 1",
        (account_id, boundary, current["created"] - 900),
    ).fetchone()
    from .studio_conversation_focus import same_focus

    if (
        prior is None
        or prior[0] != previous_event
        or not same_focus(db, account_id, event_id, previous_event)
    ):
        return None
    row = db.execute(
        "SELECT t.id FROM owner_action_links l JOIN tasks t ON t.id=l.action_id AND t.account_id=l.account_id "
        "WHERE l.account_id=? AND l.event_id=? AND t.epoch=? AND t.kind='action' "
        "AND json_extract(t.args,'$.name') IN ('calendar.create','calendar.update') "
        "AND t.state IN ('proposed','waiting','running','verified','failed','uncertain')",
        (account_id, previous_event, epoch),
    ).fetchone()
    return candidate if row is not None else None


def persisted_clause(db, account_id, epoch, event_id, text):
    """Only a positively marked, actually persisted Studio event can extend
    the exact date-only planner for an already bound revision."""
    candidate = parse(text)
    if candidate is None or not marked_origin(db, account_id, epoch, event_id, persisted=True):
        return None
    source = db.execute(
        "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
        (account_id, event_id),
    ).fetchone()
    return candidate.clause if source is not None and source[0] == text else None
