"""Read and watch one explicitly selected Messages route."""

from collections import Counter
import math
from pathlib import Path
import re
import sqlite3
import time

from ..messages_conversation import (
    MessagesDelivery,
    MessagesIngressProof,
    MessagesRoute,
    messages_route_digest,
)
from .mac_attributed_text import MAX_ARCHIVE_BYTES, MAX_TEXT_BYTES, decode_attributed_text
from .messages import _IMESSAGE_GUID, messages_binding
from .provider_time import fresh_provider_time, fresh_provider_window
from .sqlite_reads import read_connection


_PARTICIPANT = re.compile(r"\+[1-9][0-9]{7,14}|[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+")
_GUID = re.compile(r"[A-Za-z0-9_.:-]{1,160}")
_DISPATCH_ID = re.compile(r"[0-9a-f]{32}")
_APPLE_EPOCH = 978307200
_PAGE_SIZE = 32


def _valid_chat_binding(participant, login):
    return (
        type(participant) is str
        and 1 <= len(participant) <= 160
        and _PARTICIPANT.fullmatch(participant) is not None
        and type(login) is str
        and 1 <= len(login) <= 256
        and login.isascii()
        and login.isprintable()
        and bool(login.strip())
    )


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


def _on_thread(db, message_id, chat_id):
    links = db.execute(
        "SELECT chat_id FROM chat_message_join WHERE message_id=? LIMIT 2", (message_id,)
    ).fetchall()
    return len(links) == 1 and links[0]["chat_id"] == chat_id


def _message_state(db, guid, chat_id, handle_id, *, delivery_window=None):
    dispatch_fields = ", date" if delivery_window is not None else ""
    rows = db.execute(
        "SELECT rowid, guid, service, is_from_me, handle_id, is_sent, is_delivered, date_delivered, error "
        f"{dispatch_fields} FROM message WHERE guid=? COLLATE NOCASE LIMIT 2",
        (guid,),
    ).fetchall()
    if len(rows) != 1:
        return "missing" if not rows else "ambiguous"
    message = rows[0]
    if (
        type(message["guid"]) is not str
        or message["guid"].lower() != guid.lower()
        or message["service"] != "iMessage"
        or not _on_thread(db, message["rowid"], chat_id)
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
        if delivery_window is not None:
            earliest, latest = delivery_window
            sent_at = message["date"]
            if type(sent_at) is not int or not earliest < sent_at <= delivered_at <= latest:
                return "outbound-delivery-time-unverified"
        return "outbound-delivery-marked"
    return "outbound-sent-locally"


class MacMessagesInbox:
    """Resolve a single, post-opt-in native GUID for the shared text intake."""

    def __init__(
        self,
        database: Path,
        *,
        route,
        participant,
        account_login,
        grant,
        input_since,
        authorized,
        clock=time.time,
    ):
        if (
            type(route) is not MessagesRoute
            or not _valid_chat_binding(participant, account_login)
            or type(grant) is not str
            or not _GUID.fullmatch(grant)
            or type(input_since) not in (int, float)
            or not _APPLE_EPOCH < input_since <= clock()
            or not callable(authorized)
        ):
            raise ValueError("invalid-messages-inbox")
        self.database = database
        self.route, self.participant, self.account_login = route, participant, account_login
        self.grant, self.input_since, self.authorized, self.clock = grant, input_since, authorized, clock

    def current(self):
        try:
            return self.authorized(self.route) == self.grant
        except Exception:
            return False

    def _watch_page(self, after):
        earliest, latest = fresh_provider_window(self.clock())
        # Leave rounding at the boundary to the resolver's exact time checks.
        start = math.floor((max(earliest, self.input_since) - _APPLE_EPOCH) * 1_000_000_000)
        end = math.ceil((latest - _APPLE_EPOCH) * 1_000_000_000)
        with read_connection(self.database, timeout=0.5) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            _, target = _find_chat(db, self.participant, self.account_login)
            if target is None:
                return []
            chat_id, handle = target
            return db.execute(
                "SELECT m.date, m.rowid, m.guid FROM chat_message_join j "
                "JOIN message m ON m.rowid=j.message_id "
                "WHERE j.chat_id=? AND m.handle_id=? AND m.service='iMessage' AND m.is_from_me=0 "
                "AND m.item_type=0 AND m.cache_has_attachments=0 "
                "AND COALESCE(m.associated_message_type,0)=0 AND COALESCE(m.date_edited,0)=0 "
                "AND typeof(m.date)='integer' AND m.date BETWEEN ? AND ? AND (m.date,m.rowid)>(?,?) "
                "AND typeof(m.guid)='text' AND length(m.guid) BETWEEN 1 AND 160 "
                "ORDER BY m.date,m.rowid LIMIT ?",
                (chat_id, handle, start, end, *(after or (start, 0)), _PAGE_SIZE),
            ).fetchall()

    def _fresh_row(self, db, guid):
        _, target = _find_chat(db, self.participant, self.account_login)
        if target is None:
            return None
        chat_id, handle = target
        columns = {row["name"] for row in db.execute("PRAGMA table_info(message)")}
        retracted = "date_retracted" if "date_retracted" in columns else "NULL AS date_retracted"
        rows = db.execute(
            "SELECT rowid, service, is_from_me, handle_id, date, item_type, associated_message_type, "
            f"date_edited,{retracted},cache_has_attachments FROM message WHERE guid=? COLLATE NOCASE LIMIT 2",
            (guid,),
        ).fetchall()
        if len(rows) != 1:
            return None
        row = rows[0]
        if (
            (
                row["service"],
                row["is_from_me"],
                row["handle_id"],
                row["item_type"],
                row["cache_has_attachments"],
            )
            != ("iMessage", 0, handle, 0, 0)
            or row["associated_message_type"] not in (0, None)
            or row["date_edited"] not in (0, None)
            or row["date_retracted"] not in (0, None)
            or type(row["date"]) is not int
            or not _on_thread(db, row["rowid"], chat_id)
        ):
            return None
        sent_at = _APPLE_EPOCH + row["date"] / 1_000_000_000
        now = self.clock()
        if min(sent_at, now) <= self.input_since or not fresh_provider_time(sent_at, now):
            return None
        return row["rowid"], sent_at

    def resolve(self, guid):
        if type(guid) is not str or not _GUID.fullmatch(guid) or not self.current():
            return None
        guid = guid.lower()
        try:
            with read_connection(self.database, timeout=0.5) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                selected = self._fresh_row(db, guid)
        except sqlite3.Error:
            return None
        if selected is None:
            return None
        rowid, sent_at = selected

        def read_text():
            if not self.current():
                return ""
            try:
                with read_connection(self.database, timeout=0.5) as db:
                    db.execute("PRAGMA trusted_schema=OFF")
                    if self._fresh_row(db, guid) != selected:
                        return ""
                    row = db.execute(
                        "SELECT CASE WHEN typeof(text)='text' AND length(CAST(text AS BLOB)) BETWEEN 1 AND ? "
                        "THEN text END AS plain, text IS NULL OR text='' AS archived FROM message WHERE rowid=?",
                        (MAX_TEXT_BYTES, rowid),
                    ).fetchone()
                    if row is None:
                        return ""
                    if not row["archived"]:
                        return row["plain"] or ""
                    archive = db.execute(
                        "SELECT attributedBody FROM message WHERE rowid=? AND typeof(attributedBody)='blob' "
                        "AND length(attributedBody) BETWEEN 1 AND ?",
                        (rowid, MAX_ARCHIVE_BYTES),
                    ).fetchone()
            except sqlite3.Error:
                return ""
            return decode_attributed_text(archive[0]) if archive is not None else ""

        return MessagesIngressProof(
            self.route, guid, "incoming", "iMessage", True, self.grant, read_text, sent_at
        )


class MacMessagesWatcher:
    """Discover recent GUIDs and pass them through the bound pilot intake."""

    def __init__(self, inbox, pilot, account_id):
        self.inbox, self.pilot, self.account_id = inbox, pilot, account_id
        self._after: tuple[int, int] | None = None

    def poll_once(self, *, stop=None):
        """Process one page and return status counts without message data."""
        if stop is not None and stop.is_set():
            return {}
        inbox = self.inbox
        channel = self.pilot.messages.get(self.account_id)
        if (
            channel is None
            or channel.transport != "iMessage"
            or channel.route != inbox.route
            or channel._resolve != inbox.resolve
            or channel._grant() != inbox.grant
            or not inbox.current()
        ):
            return {"inactive": 1}

        counts: Counter[str] = Counter()
        try:
            page = inbox._watch_page(self._after)
            pending = channel.unseen_ingress(
                self.pilot.store,
                self.account_id,
                (row["guid"].lower() for row in page if _GUID.fullmatch(row["guid"])),
            )
            for guid in pending:
                if stop is not None and stop.is_set():
                    return dict(counts)
                counts[self.pilot.ingest_messages(self.account_id, guid, expected_channel=channel)] += 1
        except sqlite3.Error:
            counts["unavailable"] += 1
            return dict(counts)

        # Wrap even after successful reads. The chat link or text can be
        # committed after a row was first encountered during the sweep.
        self._after = (page[-1]["date"], page[-1]["rowid"]) if len(page) == _PAGE_SIZE else None
        return dict(counts)

    def run(self, stop, *, receipts=None):
        """Poll intake and optional delivery in the relay's foreground."""
        while not stop.is_set():
            self.poll_once(stop=stop)
            if receipts is not None:
                receipts.poll_once(self.pilot, stop=stop)
            stop.wait(1)


class MacMessagesReceipts:
    """Reconcile Apple delivery for an already correlated dispatch on this Mac route."""

    _ISSUED = (
        "account_id=? AND kind='sms' AND stage='issuing' AND imessage_native_required=1 "
        "AND json_extract(args,'$.messages_binding')=?"
    )
    # Erasure can retire the submission state while retaining the causal acceptance receipt.
    _BOUND_DELIVERY = (
        "state IN ('submitted','uncertain') AND native_message_id IS NOT NULL "
        "AND json_extract(result,'$.transport')='iMessage' "
        "AND json_extract(result,'$.dispatch_id')=id "
        "AND json_extract(result,'$.provider_message_id')=native_message_id"
    )

    def __init__(self, inbox, store, account_id, *, resolve_acceptance):
        if not callable(resolve_acceptance):
            raise ValueError("imessage-acceptance-resolver-required")
        self.inbox, self.store, self.account_id = inbox, store, account_id
        self._binding = messages_binding(messages_route_digest(inbox.route), inbox.grant)
        self._resolve_acceptance = resolve_acceptance
        self._after = 0

    def resolve(self, ingress):
        """Resolve a local dispatch ID or separately authenticated acceptance evidence."""
        if not self.inbox.current():
            return None
        operation = ingress
        acceptance = None
        if type(ingress) is not str or not _DISPATCH_ID.fullmatch(ingress):
            acceptance = self._resolve_acceptance(ingress)
            if (
                type(acceptance) is not MessagesDelivery
                or acceptance.status != "accepted"
                or acceptance.route != self.inbox.route
                or acceptance.transport != "iMessage"
                or type(acceptance.dispatch_id) is not str
                or not _DISPATCH_ID.fullmatch(acceptance.dispatch_id)
            ):
                return None
            operation = acceptance.dispatch_id
        with self.store.read_db(timeout=0.5) as db:
            row = db.execute(
                f"SELECT native_message_id,({self._BOUND_DELIVERY}) AS bound "
                f"FROM tasks WHERE id=? AND {self._ISSUED}",
                (operation, self.account_id, self._binding),
            ).fetchone()
        if row is None or not self.inbox.current():
            return None
        if acceptance is not None:
            return acceptance
        native = row["native_message_id"]
        if not row["bound"] or type(native) is not str or not _IMESSAGE_GUID.fullmatch(native):
            return None
        inbox = self.inbox
        _, latest = fresh_provider_window(inbox.clock())
        bounds = (
            (inbox.input_since - _APPLE_EPOCH) * 1_000_000_000,
            (latest - _APPLE_EPOCH) * 1_000_000_000,
        )
        with read_connection(inbox.database, timeout=0.5) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            _, target = _find_chat(db, inbox.participant, inbox.account_login)
            if target is None or _message_state(db, native, *target, delivery_window=bounds) != (
                "outbound-delivery-marked"
            ):
                return None
        if not inbox.current():
            return None
        return MessagesDelivery(inbox.route, operation, "delivered", "iMessage", native)

    def poll_once(self, pilot, *, stop=None):
        """Check a bounded page of journaled submissions without sending."""
        if stop is not None and stop.is_set():
            return {}
        channel = pilot.messages.get(self.account_id)
        if (
            pilot.store is not self.store
            or channel is None
            or channel.transport != "iMessage"
            or not channel.require_native_receipt
            or channel._verify_delivery != self.resolve
            or not channel.current(self._binding)
            or not self.inbox.current()
        ):
            return {"inactive": 1}
        counts: Counter[str] = Counter()
        try:
            with self.store.read_db(timeout=0.5) as db:
                page = db.execute(
                    f"SELECT rowid,id FROM tasks WHERE {self._ISSUED} AND {self._BOUND_DELIVERY} "
                    "AND rowid>? ORDER BY rowid LIMIT ?",
                    (self.account_id, self._binding, self._after, _PAGE_SIZE),
                ).fetchall()
            for row in page:
                if stop is not None and stop.is_set():
                    return dict(counts)
                status = pilot.messages_delivery(self.account_id, row["id"], expected_channel=channel)
                counts[status] += 1
        except sqlite3.Error:
            counts["unavailable"] += 1
            return dict(counts)
        self._after = page[-1]["rowid"] if len(page) == _PAGE_SIZE else 0
        return dict(counts)


def inspect_readiness(database: Path, binding: dict) -> dict[str, str]:
    """Read routing flags only. An observed Apple row cannot authorize pilot work."""
    if set(binding) not in (
        {"participant", "account_login"},
        {"participant", "account_login", "message_guid"},
    ):
        raise ValueError("invalid-messages-binding")
    participant, login = binding["participant"], binding["account_login"]
    guid = binding.get("message_guid")
    if not _valid_chat_binding(participant, login) or (
        "message_guid" in binding and (type(guid) is not str or not _GUID.fullmatch(guid))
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
