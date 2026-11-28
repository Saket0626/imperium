"""Metadata-only recent normal-owner conversation inspection.

No message content, provider rows, identifiers, action payload or inference is
returned. A bounded partial view positively identifies current-session Studio
turns and authenticated timestamped text ingress; unknown routes are omitted.
"""

from __future__ import annotations

import math
import re
import sqlite3
from datetime import datetime, timezone

from .presence import private_revision_turn, unbound_private_action
from .privacy import blocked
from .store import identity, utc

VERSION = "studio-conversation-activity-v1"
LIMIT = 16
SCAN_LIMIT = 80
WINDOW_SECONDS = 7 * 86400
MAX_REPLY_PARTS = 20


def _current(session, scope, generation, db):
    if (
        session.crew_profile
        or getattr(session, "_carrier_live", None) is not None
        or session._active_session(db) is None
        or session.busy
        or session.reply is not None
        or session.listening_context is not None
        or session.generation != generation
    ):
        return False
    account = db.execute(
        "SELECT enabled,provisioned,epoch,sms_provider FROM accounts WHERE id=?", (session.account_id,)
    ).fetchone()
    if (
        not account
        or not account["enabled"]
        or not account["provisioned"]
        or account["epoch"] != session.epoch
        or account["sms_provider"] == "local"
    ):
        return False
    row = db.execute(
        "SELECT generation,enabled,muted FROM company_state WHERE account_id=?",
        (session.account_id,),
    ).fetchone()
    return (row["generation"] if row else 0) == scope and not (row and (row["enabled"] or row["muted"]))


def _local(db, session, event, scope):
    # Older sessions do not persist carrier-vs-browser origin. Only the
    # authenticated current browser's own session can be labelled Studio.
    row = db.execute(
        "SELECT t.state,t.heard,t.action_id,"
        "(SELECT length(m.content) FROM messages m WHERE m.account_id=t.account_id AND m.event_id=t.event_id "
        "AND m.role='assistant' AND m.journal_reply=0) AS characters "
        "FROM local_voice_turns t JOIN local_voice_sessions s ON s.id=t.session_id "
        "WHERE t.account_id=? AND t.event_id=? AND t.session_id=? AND s.account_id=t.account_id AND s.epoch=?",
        (session.account_id, event, session.id, session.epoch),
    ).fetchone()
    if not row or row["action_id"] is not None:
        return None
    if row["state"] == "displayed" and row["heard"] == 0 and row["characters"]:
        return "studio", "displayed"
    if row["state"] == "played" and row["characters"] and row["heard"] == row["characters"]:
        return "studio", "playback-acknowledged"
    if row["state"] == "interrupted":
        return "studio", "interrupted"
    return None


def _delivered(db, account, row, channel, binding, now):
    if (
        row["state"] != "delivered"
        or row["delivery"] != "delivered"
        or type(row["observed"]) is not str
        or row["binding"] != binding
        or row["error"] is not None
        or blocked(db, account, row["id"])
    ):
        return False
    try:
        instant = datetime.fromisoformat(row["observed"])
        if (
            instant.utcoffset() != timezone.utc.utcoffset(instant)
            or not row["created"] <= instant.timestamp() <= now
        ):
            return False
    except (ValueError, TypeError, OverflowError, OSError):
        return False
    if channel == "sms":
        return bool(
            type(row["external_id"]) is str
            and row["external_id"]
            and db.execute(
                "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='provider-boundary' "
                "AND json_extract(detail,'$.provider')='bandwidth' "
                "AND json_extract(detail,'$.phase')='terminal-applied' "
                "AND json_extract(detail,'$.delivery')='delivered' LIMIT 1",
                (account, row["id"]),
            ).fetchone()
        )
    transport = {"telegram": "Telegram", "imessage": "iMessage", "rcs": "RCS"}[channel]
    if row["transport"] != transport or row["dispatch"] != row["id"]:
        return False
    if channel == "telegram":
        return bool(
            row["evidence"] == "authenticated-owner-reply-to-exact-bot-message"
            and db.execute(
                "SELECT 1 FROM telegram_sends WHERE account_id=? AND operation=? AND binding=? AND state='accepted' "
                "AND reply_event_id IS NOT NULL AND reply_observed_at IS NOT NULL AND provider_sent_at IS NOT NULL "
                "AND CAST(provider_message_id AS TEXT)=?",
                (account, row["id"], binding, row["provider_message_id"]),
            ).fetchone()
        )
    if channel == "rcs" or row["imessage_required"]:
        return bool(
            type(row["native_id"]) is str
            and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", row["native_id"])
            and row["provider_message_id"] == row["native_id"]
        )
    return True


def _text(db, session, event, scope, now):
    account = session.account_id
    task_id = identity(account, "conversation", event)
    row = db.execute(
        "SELECT r.bandwidth_created_at,r.rcs_sent_at,r.imessage_sent_at,r.telegram_sent_at,"
        "json_extract(t.args,'$.messages_binding') AS binding "
        "FROM receipts r JOIN tasks t ON t.account_id=r.account_id AND t.id=? AND t.kind='conversation' "
        "AND json_extract(t.args,'$.event_id')=r.event_id "
        "JOIN normal_turns n ON n.account_id=t.account_id AND n.event_id=t.id AND n.generation=? "
        "JOIN messages m ON m.account_id=t.account_id AND m.event_id=t.id AND m.role='assistant' AND m.journal_reply=0 "
        "WHERE r.account_id=? AND r.event_id=? AND t.epoch=? AND t.state='verified' "
        "AND json_type(t.result,'$.reply')='text' AND json_extract(t.result,'$.reply')=m.content "
        "AND json_extract(t.result,'$.action') IS NULL "
        "AND json_extract(t.result,'$.presentation.work_status') IS NULL "
        "AND json_extract(t.result,'$.presentation.calendar_refresh_job') IS NULL "
        "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=t.account_id AND c.event_id=t.id) "
        "AND NOT EXISTS(SELECT 1 FROM company_recall_exclusions c WHERE c.account_id=t.account_id AND c.event_id=t.id)",
        (task_id, scope, account, event, session.epoch),
    ).fetchone()
    if not row or blocked(db, account, task_id) or private_revision_turn(db, account, task_id):
        return None
    evidence = [
        (channel, row[key])
        for channel, key in (
            ("sms", "bandwidth_created_at"),
            ("rcs", "rcs_sent_at"),
            ("imessage", "imessage_sent_at"),
            ("telegram", "telegram_sent_at"),
        )
        if row[key] is not None
    ]
    if len(evidence) != 1:
        return None
    channel, sent = evidence[0]
    if type(sent) not in (int, float) or not math.isfinite(sent) or not 0 < sent <= now + 5:
        return None
    binding = row["binding"]
    if (channel == "sms" and binding is not None) or (
        channel != "sms" and (not isinstance(binding, str) or not binding)
    ):
        return None
    children = db.execute(
        "SELECT t.id,t.state,t.error,t.created,t.native_message_id AS native_id,t.imessage_native_required AS imessage_required,"
        "json_extract(t.args,'$.messages_binding') AS binding,"
        "json_extract(t.result,'$.delivery') AS delivery,json_extract(t.result,'$.retrieved_at') AS observed,"
        "json_extract(t.result,'$.dispatch_id') AS dispatch,json_extract(t.result,'$.transport') AS transport,"
        "json_extract(t.result,'$.delivery_evidence') AS evidence,json_extract(t.result,'$.external_id') AS external_id,"
        "json_extract(t.result,'$.provider_message_id') AS provider_message_id "
        "FROM tasks t JOIN normal_turns n ON n.account_id=t.account_id AND n.event_id=t.id AND n.generation=? "
        "WHERE t.account_id=? AND t.parent=? AND t.kind='sms' AND t.epoch=? "
        "LIMIT ?",
        (scope, account, task_id, session.epoch, MAX_REPLY_PARTS + 1),
    ).fetchall()
    # All exact direct children must be accounted for, including a missing
    # normal alias or a part retired during privacy cleanup.
    count = db.execute(
        "SELECT count(*) FROM tasks WHERE account_id=? AND parent=? AND kind='sms'",
        (account, task_id),
    ).fetchone()[0]
    delivered = 0 < count == len(children) <= MAX_REPLY_PARTS and all(
        _delivered(db, account, part, channel, binding, now) for part in children
    )
    return channel, "delivery-verified" if delivered else "reply-recorded-delivery-unverified"


def read(session, scope, generation):
    """Return a bounded read-only page or None, never an inferred transcript."""
    if type(scope) is not int or scope < 0 or type(generation) is not int or generation < 0:
        return None
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            if not _current(session, scope, generation, db):
                return None
            now, account = session.store.clock(), session.account_id
            offline = bool(session.owner_offline)
            query = (
                "SELECT m.event_id,m.created FROM messages m JOIN normal_turns n "
                "ON n.account_id=m.account_id AND n.event_id=m.event_id AND n.generation=? "
                "WHERE m.account_id=? AND m.role='user' AND m.created>=? AND m.created<=? "
                "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=m.account_id AND c.event_id=m.event_id) "
                "AND NOT EXISTS(SELECT 1 FROM company_recall_exclusions c WHERE c.account_id=m.account_id AND c.event_id=m.event_id) "
                "AND NOT EXISTS(SELECT 1 FROM privacy_items p WHERE p.account_id=m.account_id AND p.item_id=m.event_id) "
                "AND NOT EXISTS(SELECT 1 FROM owner_action_links o WHERE o.account_id=m.account_id AND o.event_id=m.event_id) "
            )
            params = [scope, account, now - WINDOW_SECONDS, now]
            if offline:
                query += "AND EXISTS(SELECT 1 FROM local_voice_turns t WHERE t.account_id=m.account_id AND t.event_id=m.event_id AND t.session_id=?) "
                params.append(session.id)
            rows = db.execute(query + "ORDER BY m.id DESC LIMIT ?", (*params, SCAN_LIMIT)).fetchall()
            entries = []
            for row in rows:
                event = row["event_id"]
                if private_revision_turn(db, account, event) or unbound_private_action(db, account, event):
                    continue
                result = _local(db, session, event, scope)
                if result is None and not offline:
                    result = _text(db, session, event, scope, now)
                if result is not None:
                    entries.append(
                        {"channel": result[0], "status": result[1], "received_at": utc(row["created"])}
                    )
                    if len(entries) == LIMIT:
                        break
            return {
                "version": VERSION,
                "coverage": "current-offline-session" if offline else "recent-confirmed-routes",
                "complete": False,
                "entries": entries,
            }
    except (sqlite3.Error, ValueError, TypeError, OverflowError, OSError):
        return None
