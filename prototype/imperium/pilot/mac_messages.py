"""Read one explicitly selected Messages route and optional message metadata."""

from pathlib import Path
import re
import sqlite3

from .sqlite_reads import read_connection


_PARTICIPANT = re.compile(r"\+[1-9][0-9]{7,14}|[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+")
_GUID = re.compile(r"[A-Za-z0-9_.:-]{1,160}")


def _find_chat(db, participant, login):
    guid = "iMessage;-;" + participant
    rows = db.execute(
        "SELECT rowid, guid, chat_identifier, service_name, account_login FROM chat WHERE guid=? LIMIT 2",
        (guid,),
    ).fetchall()
    if len(rows) != 1:
        return ("missing" if not rows else "ambiguous"), None
    chat = rows[0]
    if tuple(chat)[1:] != (guid, participant, "iMessage", login):
        return "route-mismatch", None
    members = db.execute(
        "SELECT j.handle_id, h.id, h.service FROM chat_handle_join j "
        "LEFT JOIN handle h ON h.rowid=j.handle_id WHERE j.chat_id=? LIMIT 2",
        (chat["rowid"],),
    ).fetchall()
    if len(members) != 1 or tuple(members[0])[1:] != (participant, "iMessage"):
        return "participant-mismatch", None
    return "matched", (chat["rowid"], members[0]["handle_id"])


def _message_state(db, guid, chat_id, handle_id):
    rows = db.execute(
        "SELECT rowid, guid, service, is_from_me, handle_id, is_sent, is_delivered, date_delivered, error "
        "FROM message WHERE guid=? LIMIT 2",
        (guid,),
    ).fetchall()
    if len(rows) != 1:
        return "missing" if not rows else "ambiguous"
    message = rows[0]
    links = db.execute(
        "SELECT chat_id FROM chat_message_join WHERE message_id=? LIMIT 2", (message["rowid"],)
    ).fetchall()
    if (
        message["guid"] != guid
        or message["service"] != "iMessage"
        or len(links) != 1
        or links[0]["chat_id"] != chat_id
    ):
        return "route-mismatch"
    sender, target = message["is_from_me"], message["handle_id"]
    if sender == 0 and target == handle_id:
        return "inbound-observed"
    if sender != 1 or target not in (0, handle_id):
        return "route-mismatch"
    error = message["error"]
    if type(error) is int and error != 0:
        return "outbound-error-recorded"
    if error != 0 or message["is_sent"] != 1:
        return "outbound-pending"
    delivered_at = message["date_delivered"]
    if message["is_delivered"] == 1 and type(delivered_at) is int and delivered_at > 0:
        return "outbound-delivery-marked"
    return "outbound-sent-locally"


def inspect_readiness(database: Path, binding: dict) -> dict[str, str]:
    """Read routing flags only. An observed Apple row cannot authorize pilot work."""
    if set(binding) not in (
        {"participant", "account_login"},
        {"participant", "account_login", "message_guid"},
    ):
        raise ValueError("invalid-messages-binding")
    participant, login = binding["participant"], binding["account_login"]
    guid = binding.get("message_guid")
    if (
        type(participant) is not str
        or not 1 <= len(participant) <= 160
        or not _PARTICIPANT.fullmatch(participant)
        or type(login) is not str
        or not 1 <= len(login) <= 256
        or not login.isascii()
        or not login.isprintable()
        or not login.strip()
        or ("message_guid" in binding and (type(guid) is not str or not _GUID.fullmatch(guid)))
    ):
        raise ValueError("invalid-messages-binding")
    report = {
        "route": "unverified",
        "message_record": "not-checked" if guid else "not-requested",
        "handset_delivery": "unverified",
    }
    try:
        with read_connection(database, timeout=0.5) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            report["route"], target = _find_chat(db, participant, login)
            if guid and target:
                report["message_record"] = _message_state(db, guid, *target)
    except sqlite3.Error as error:
        reason = "schema-unverified" if error.sqlite_errorcode == sqlite3.SQLITE_ERROR else "unreadable"
        if report["route"] == "matched":
            report["message_record"] = reason
        else:
            report["route"] = reason
    return report
