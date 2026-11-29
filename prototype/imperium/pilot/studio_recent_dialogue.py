"""Explicit, bounded owner view of existing ordinary conversation text.

No new transcript copy, provider call, model, or action authority. Earlier
Studio sessions need a positive authenticated origin marker. Text routes need
the existing exact journal/ingress proof and truthful delivery status.
"""

from __future__ import annotations

import math
import sqlite3

from .presence import current_db, private_revision_turn, unbound_private_action
from .privacy import blocked
from .store import identity, utc
from .studio_conversation_activity import _current, _text, SCAN_LIMIT, WINDOW_SECONDS

VERSION = "studio-recent-dialogue-v1"
LIMIT = 8
MAX_MESSAGE = 2000
MAX_TOTAL = 12000


def _ordinary_text(value):
    return (
        type(value) is str and 0 < len(value) <= MAX_MESSAGE and bool(value.strip()) and "\x00" not in value
    )


def _studio_reply(db, session, event, offline, now):
    row = db.execute(
        "SELECT t.state,t.heard,t.session_id,t.generation,a.content,a.created "
        "FROM local_voice_turns t JOIN local_voice_sessions s ON s.id=t.session_id "
        "JOIN studio_session_origins o ON o.session_id=s.id "
        "JOIN messages a ON a.account_id=t.account_id AND a.event_id=t.event_id "
        "AND a.role='assistant' AND a.journal_reply=0 "
        "WHERE t.account_id=? AND t.event_id=? AND s.account_id=t.account_id AND s.epoch=? "
        "AND o.mode=? AND t.action_id IS NULL AND a.created<=?",
        (session.account_id, event, session.epoch, "offline" if offline else "normal", now),
    ).fetchone()
    if (
        row is None
        or (offline and row["session_id"] != session.id)
        or event != f"local-voice:{row['session_id']}:{row['generation']}"
        or not _ordinary_text(row["content"])
    ):
        return None
    size = len(row["content"])
    if row["state"] == "displayed" and row["heard"] == 0:
        presentation = "displayed"
    elif row["state"] == "played" and row["heard"] == size:
        presentation = "playback-acknowledged"
    elif row["state"] == "interrupted" and row["heard"] == size:
        presentation = "interrupted-prefix"
    else:
        return None
    origin = "current-studio" if row["session_id"] == session.id else "earlier-studio"
    return "studio", origin, presentation, row["content"], row["created"]


def _text_reply(db, session, event, scope, now, owner_text):
    evidence = _text(db, session, event, scope, now)
    if evidence is None:
        return None
    action = identity(session.account_id, "conversation", event)
    row = db.execute(
        "SELECT m.content,m.created FROM messages m JOIN tasks t ON t.account_id=m.account_id AND t.id=m.event_id "
        "WHERE m.account_id=? AND m.event_id=? AND m.role='assistant' AND m.journal_reply=0 "
        "AND t.epoch=? AND t.state='verified' AND json_extract(t.result,'$.reply')=m.content "
        "AND json_extract(t.args,'$.text')=? "
        "AND m.created<=?",
        (session.account_id, action, session.epoch, owner_text, now),
    ).fetchone()
    if (
        row is None
        or not _ordinary_text(row["content"])
        or blocked(db, session.account_id, action)
        or private_revision_turn(db, session.account_id, action)
        or unbound_private_action(db, session.account_id, action)
    ):
        return None
    return evidence[0], "authenticated-text", evidence[1], row["content"], row["created"]


def read(session, scope, generation):
    if type(scope) is not int or scope < 0 or type(generation) is not int or generation < 0:
        return None
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            if not _current(session, scope, generation, db):
                return None
            offline = bool(session.owner_offline)
            origin = db.execute(
                "SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)
            ).fetchone()
            if origin is None or origin[0] != ("offline" if offline else "normal"):
                return None
            now, owner = session.store.clock(), session.account_id
            if type(now) not in (float, int) or not math.isfinite(now):
                return None
            rows = db.execute(
                "SELECT m.event_id,m.content,m.created FROM messages m JOIN normal_turns n "
                "ON n.account_id=m.account_id AND n.event_id=m.event_id AND n.generation=? "
                "WHERE m.account_id=? AND m.role='user' AND m.created>=? AND m.created<=? "
                "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=m.account_id AND c.event_id=m.event_id) "
                "AND NOT EXISTS(SELECT 1 FROM company_recall_exclusions c WHERE c.account_id=m.account_id AND c.event_id=m.event_id) "
                "AND NOT EXISTS(SELECT 1 FROM privacy_items p WHERE p.account_id=m.account_id AND p.item_id=m.event_id) "
                "AND NOT EXISTS(SELECT 1 FROM owner_action_links l WHERE l.account_id=m.account_id AND l.event_id=m.event_id) "
                "ORDER BY m.created DESC,m.id DESC LIMIT ?",
                (scope, owner, now - WINDOW_SECONDS, now, SCAN_LIMIT),
            ).fetchall()
            entries, total = [], 0
            for row in rows:
                event = row["event_id"]
                if (
                    not _ordinary_text(row["content"])
                    or not current_db(db, owner, event)
                    or blocked(db, owner, event)
                    or private_revision_turn(db, owner, event)
                    or unbound_private_action(db, owner, event)
                ):
                    continue
                reply = _studio_reply(db, session, event, offline, now)
                if reply is None and not offline:
                    reply = _text_reply(db, session, event, scope, now, row["content"])
                if reply is None or not row["created"] <= reply[4] <= now:
                    continue
                size = len(row["content"]) + len(reply[3])
                if total + size > MAX_TOTAL:
                    break
                entries.append(
                    {
                        "channel": reply[0],
                        "origin": reply[1],
                        "presentation": reply[2],
                        "received_at": utc(row["created"]),
                        "reply_at": utc(reply[4]),
                        "owner_text": row["content"],
                        "reply_text": reply[3],
                    }
                )
                total += size
                if len(entries) == LIMIT:
                    break
            return {
                "version": VERSION,
                "coverage": "current-offline-session" if offline else "recent-confirmed-scope",
                "complete": False,
                "entries": entries,
            }
    except (sqlite3.Error, ValueError, TypeError, OverflowError, OSError, KeyError):
        return None
