"""Private Telegram poll and acceptance journal; no public ingress or replay.

The existing Pilot remains the only conversational/action executor. This
module verifies the exact provider route, durably fences each issued send,
and distinguishes API acceptance from an owner's later authenticated reply
to that exact bot message. It does not provision a live bot or start workers.
"""

from hashlib import sha256
import json
import re
import secrets
import sqlite3

from .contracts import ProviderError
from .provider_time import parse_provider_time
from .store import identity, utc
from .telegram_transport import Incoming, OwnerRoute, TelegramBotTransport


OPERATION = re.compile(r"[a-f0-9]{32}\Z")
POLL_LEASE_SECONDS = 120
CURSOR_MAX_AGE = 6 * 24 * 60 * 60
PACING_SECONDS = 1.1


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def route_binding(route: OwnerRoute, account_id):
    key = identity("telegram", str(route.bot_id), str(route.chat_id), str(route.user_id))
    grant = digest(
        json.dumps([account_id, route.revision, route.input_since, route.expires_at], separators=(",", ":"))
    )
    return key, key + ":" + grant


class TelegramJournal:
    def __init__(self, store):
        self.store = store
        with store.db() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS telegram_cursors (
                    account_id TEXT NOT NULL, binding TEXT NOT NULL, next_offset INTEGER,
                    last_poll REAL NOT NULL, PRIMARY KEY(account_id,binding)
                );
                CREATE TABLE IF NOT EXISTS telegram_poll_leases (
                    route_key TEXT PRIMARY KEY, nonce TEXT NOT NULL, until REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS telegram_bot_routes (
                    bot_key TEXT PRIMARY KEY, account_id TEXT NOT NULL, binding TEXT NOT NULL, revision INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS telegram_sends (
                    operation TEXT PRIMARY KEY, account_id TEXT NOT NULL, binding TEXT NOT NULL,
                    body_sha256 TEXT NOT NULL, state TEXT NOT NULL, issued_at REAL NOT NULL,
                    provider_message_id INTEGER, provider_sent_at INTEGER, reply_event_id TEXT,
                    reply_message_id INTEGER, reply_sent_at INTEGER, reply_observed_at REAL,
                    UNIQUE(account_id,binding,provider_message_id)
                );
                """
            )

    def admit_bot(self, key, account_id, binding, revision):
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM telegram_bot_routes WHERE bot_key=?", (key,)).fetchone()
            if existing is not None:
                if existing["account_id"] != account_id:
                    return False
                if existing["binding"] == binding and existing["revision"] == revision:
                    return True
                if revision <= existing["revision"]:
                    return False
            db.execute(
                "INSERT INTO telegram_bot_routes(bot_key,account_id,binding,revision) VALUES(?,?,?,?) "
                "ON CONFLICT(bot_key) DO UPDATE SET binding=excluded.binding,revision=excluded.revision",
                (key, account_id, binding, revision),
            )
            return True

    def bot_current(self, key, account_id, binding):
        with self.store.read_db() as db:
            return (
                db.execute(
                    "SELECT 1 FROM telegram_bot_routes WHERE bot_key=? AND account_id=? AND binding=?",
                    (key, account_id, binding),
                ).fetchone()
                is not None
            )

    def lease(self, key):
        nonce, now = secrets.token_hex(16), self.store.clock()
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "INSERT INTO telegram_poll_leases(route_key,nonce,until) VALUES(?,?,?) "
                "ON CONFLICT(route_key) DO UPDATE SET nonce=excluded.nonce,until=excluded.until "
                "WHERE telegram_poll_leases.until<=?",
                (key, nonce, now + POLL_LEASE_SECONDS, now),
            ).rowcount
        return nonce if changed else None

    def live_lease(self, key, nonce):
        with self.store.read_db() as db:
            return (
                db.execute(
                    "SELECT 1 FROM telegram_poll_leases WHERE route_key=? AND nonce=? AND until>?",
                    (key, nonce, self.store.clock()),
                ).fetchone()
                is not None
            )

    def release(self, key, nonce):
        with self.store.db() as db:
            db.execute("DELETE FROM telegram_poll_leases WHERE route_key=? AND nonce=?", (key, nonce))

    def cursor(self, account_id, binding):
        now = self.store.clock()
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT OR IGNORE INTO telegram_cursors(account_id,binding,last_poll) VALUES(?,?,?)",
                (account_id, binding, now),
            )
            row = db.execute(
                "SELECT next_offset,last_poll FROM telegram_cursors WHERE account_id=? AND binding=?",
                (account_id, binding),
            ).fetchone()
            # Telegram can choose a random update ID after a week without new
            # updates. Retire an old high offset without acknowledging any
            # newer queue item; no-offset poll + receipt dedup is conservative.
            # An empty poll does not refresh the last committed update age.
            if row["next_offset"] is not None and now - row["last_poll"] >= CURSOR_MAX_AGE:
                db.execute(
                    "UPDATE telegram_cursors SET next_offset=NULL,last_poll=? WHERE account_id=? AND binding=?",
                    (now, account_id, binding),
                )
                return None
            return row["next_offset"]

    def advance(self, account_id, binding, previous, update_id, key, nonce):
        now = self.store.clock()
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "UPDATE telegram_cursors SET next_offset=?,last_poll=? WHERE account_id=? AND binding=? "
                "AND next_offset IS ? AND EXISTS(SELECT 1 FROM telegram_poll_leases WHERE route_key=? AND nonce=? AND until>?)",
                (update_id + 1, now, account_id, binding, previous, key, nonce, now),
            ).rowcount
        return bool(changed)

    def touch(self, account_id, binding, key, nonce):
        # Never extend the age of a previously committed update via empty polls.
        now = self.store.clock()
        with self.store.db() as db:
            changed = db.execute(
                "UPDATE telegram_cursors SET last_poll=CASE WHEN next_offset IS NULL THEN ? ELSE last_poll END WHERE account_id=? AND binding=? "
                "AND EXISTS(SELECT 1 FROM telegram_poll_leases WHERE route_key=? AND nonce=? AND until>?)",
                (now, account_id, binding, key, nonce, now),
            ).rowcount
        return bool(changed)

    def reserve(self, account_id, binding, operation, body):
        if type(operation) is not str or not OPERATION.fullmatch(operation):
            return False
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT t.args FROM tasks t JOIN accounts a ON a.id=t.account_id "
                "WHERE t.id=? AND t.account_id=? AND t.kind='sms' AND t.state='running' "
                "AND t.stage='issuing' AND a.enabled=1 AND a.provisioned=1 AND a.epoch=t.epoch",
                (operation, account_id),
            ).fetchone()
            if row is None:
                return False
            args = json.loads(row[0])
            if args.get("messages_binding") != binding or args.get("body") != body:
                return False
            latest = db.execute(
                "SELECT MAX(issued_at) FROM telegram_sends WHERE account_id=? AND binding LIKE ?",
                (account_id, binding.partition(":")[0] + ":%"),
            ).fetchone()[0]
            if latest is not None and self.store.clock() < latest + PACING_SECONDS:
                return False
            changed = db.execute(
                "INSERT OR IGNORE INTO telegram_sends(operation,account_id,binding,body_sha256,state,issued_at) "
                "VALUES(?,?,?,?,'issuing',?)",
                (operation, account_id, binding, digest(body), self.store.clock()),
            ).rowcount
        return bool(changed)

    def fail(self, operation, binding, *, uncertain):
        with self.store.db() as db:
            db.execute(
                "UPDATE telegram_sends SET state=? WHERE operation=? AND binding=? AND state='issuing'",
                ("uncertain" if uncertain else "rejected", operation, binding),
            )

    def accepted(self, operation, binding, receipt):
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                changed = db.execute(
                    "UPDATE telegram_sends SET state='accepted',provider_message_id=?,provider_sent_at=? "
                    "WHERE operation=? AND binding=? AND body_sha256=? AND state='issuing'",
                    (receipt.message_id, receipt.sent_at, operation, binding, receipt.body_sha256),
                ).rowcount
            except sqlite3.IntegrityError:
                # A provider ID collision is ambiguity, not a second accepted send.
                changed = 0
        return bool(changed)

    def receipt(self, operation, binding):
        with self.store.read_db() as db:
            row = db.execute(
                "SELECT provider_message_id,provider_sent_at FROM telegram_sends WHERE operation=? AND binding=? AND state='accepted'",
                (operation, binding),
            ).fetchone()
            return dict(row) if row else None

    def next_send_at(self, account_id, route_key):
        with self.store.read_db() as db:
            row = db.execute(
                "SELECT MAX(issued_at) FROM telegram_sends WHERE account_id=? AND binding LIKE ?",
                (account_id, route_key + ":%"),
            ).fetchone()
            return None if row[0] is None else row[0] + PACING_SECONDS

    def record_reply(self, account_id, binding, key, event_id, incoming: Incoming, current):
        if incoming.reply_message_id is None or incoming.reply_text_sha256 is None:
            return False
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not current():
                return False
            row = db.execute(
                "SELECT s.*,t.args,t.stage,t.state AS task_state,t.epoch,a.epoch AS current_epoch "
                "FROM telegram_sends s JOIN tasks t ON t.id=s.operation "
                "JOIN accounts a ON a.id=t.account_id WHERE s.account_id=? AND s.binding=? "
                "AND s.provider_message_id=? AND s.body_sha256=? AND s.state='accepted'",
                (account_id, binding, incoming.reply_message_id, incoming.reply_text_sha256),
            ).fetchone()
            if row is None or row["epoch"] != row["current_epoch"] or row["stage"] != "issuing":
                return False
            from .privacy import blocked

            if blocked(db, account_id, row["operation"]):
                return False
            args = json.loads(row["args"])
            if (
                args.get("messages_binding") != binding
                or type(args.get("body")) is not str
                or digest(args["body"]) != incoming.reply_text_sha256
                or row["provider_sent_at"] is None
                or row["provider_sent_at"] != incoming.reply_provider_sent_at
                or row["provider_sent_at"] > incoming.sent_at
                or row["provider_message_id"] >= incoming.message_id
            ):
                return False
            if row["reply_event_id"] is not None:
                return row["reply_event_id"] == event_id or row["task_state"] == "delivered"
            outcome = self.store.delivery(
                account_id,
                row["operation"],
                row["operation"],
                "delivered",
                messages_route=key,
                messages_transport="Telegram",
                _db=db,
            )
            if outcome not in {"reconciled", "recorded", "duplicate"}:
                return False
            delivery = db.execute(
                "SELECT result FROM tasks WHERE id=? AND account_id=?", (row["operation"], account_id)
            ).fetchone()
            result = json.loads(delivery[0] or "{}")
            result.update(
                {
                    "transport": "Telegram",
                    "provider_message_id": str(row["provider_message_id"]),
                    "provider_sent_at": utc(row["provider_sent_at"]),
                    "delivery_evidence": "authenticated-owner-reply-to-exact-bot-message",
                    "reply_observed_at": utc(self.store.clock()),
                }
            )
            db.execute(
                "UPDATE tasks SET result=? WHERE id=? AND account_id=? AND state='delivered'",
                (json.dumps(result), row["operation"], account_id),
            )
            db.execute(
                "UPDATE telegram_sends SET reply_event_id=?,reply_message_id=?,reply_sent_at=?,reply_observed_at=? "
                "WHERE operation=? AND binding=? AND reply_event_id IS NULL",
                (
                    event_id,
                    incoming.message_id,
                    incoming.sent_at,
                    self.store.clock(),
                    row["operation"],
                    binding,
                ),
            )
            return True


def review_reply_precedes_approval(db, account_id, action_id, event_id, earliest, sent_at):
    """Provider's exact reply-to relation is causal evidence, not backdating.

    An approval in that same reply can be accepted without claiming the late
    local acknowledgment happened before the owner sent it. Other approvals
    retain the normal strict previous observation/receipt timing gate.
    """
    rows = db.execute(
        "SELECT t.state,t.args,t.result,s.*,s.state AS acceptance_state FROM tasks t LEFT JOIN telegram_sends s ON s.operation=t.id "
        "WHERE t.account_id=? AND t.sms_review_action=?",
        (account_id, action_id),
    ).fetchall()
    if not rows:
        return False
    for row in rows:
        args = json.loads(row["args"])
        result = json.loads(row["result"] or "{}")
        if (
            row["state"] != "delivered"
            or row["acceptance_state"] != "accepted"
            or row["operation"] is None
            or row["account_id"] != account_id
            or row["binding"] != args.get("messages_binding")
            or type(args.get("body")) is not str
            or row["body_sha256"] != digest(args["body"])
            or row["provider_message_id"] is None
            or row["provider_sent_at"] is None
            or row["reply_event_id"] is None
            or row["reply_message_id"] <= row["provider_message_id"]
            or row["reply_sent_at"] < row["provider_sent_at"]
        ):
            return False
        if row["reply_event_id"] == event_id and row["reply_sent_at"] == sent_at:
            continue
        observed = parse_provider_time(result.get("retrieved_at"))
        if observed is None or observed >= earliest or row["reply_sent_at"] >= sent_at:
            return False
    return True


def recover_accepted_send(db, account_id, operation, binding, now):
    """Recover only previously persisted exact API acceptance, never resend."""
    row = db.execute(
        "SELECT s.*,t.args,t.state AS task_state,t.stage FROM telegram_sends s JOIN tasks t ON t.id=s.operation "
        "WHERE s.account_id=? AND s.operation=? AND s.binding=? AND s.state='accepted'",
        (account_id, operation, binding),
    ).fetchone()
    if row is None or row["task_state"] != "uncertain" or row["stage"] != "issuing":
        return False
    args = json.loads(row["args"])
    if (
        args.get("messages_binding") != binding
        or type(args.get("body")) is not str
        or row["body_sha256"] != digest(args["body"])
        or row["provider_message_id"] is None
        or row["provider_sent_at"] is None
    ):
        return False
    result = {
        "dispatch_id": operation,
        "transport": "Telegram",
        "delivery": "unknown",
        "provider_message_id": str(row["provider_message_id"]),
        "provider_sent_at": utc(row["provider_sent_at"]),
        "retrieved_at": utc(now),
        "recovered_from": "persisted-api-acceptance",
    }
    db.execute(
        "UPDATE tasks SET state='submitted',error=NULL,result=?,lease=NULL WHERE id=? AND account_id=? AND state='uncertain'",
        (json.dumps(result), operation, account_id),
    )
    db.execute(
        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'telegram-acceptance-recovered','{}',?)",
        (account_id, operation, now),
    )
    return True


class TelegramChannel:
    transport = "Telegram"
    require_native_receipt = False

    def __init__(self, store, account_id, owner, client: TelegramBotTransport, *, authorized):
        self.store, self.account_id, self.owner, self.client = store, account_id, owner, client
        self.authorized = authorized
        self.route = client.route
        self.route_key, self._binding = route_binding(self.route, account_id)
        self.poll_key = identity("telegram-poll", str(self.route.bot_id))
        self.journal = TelegramJournal(store)
        account = store.account(account_id)
        if (
            account["owner"] != owner
            or not account["enabled"]
            or not account["provisioned"]
            or not self.route.active(store.clock())
            or authorized(self.route) is not True
            or not self.journal.admit_bot(self.poll_key, account_id, self._binding, self.route.revision)
        ):
            raise ValueError("telegram-route-not-admitted")

    def current(self, expected):
        try:
            account = self.store.account(self.account_id)
            return (
                expected == self._binding
                and self.route.active(self.store.clock())
                and self.authorized(self.route) is True
                and account["owner"] == self.owner
                and bool(account["enabled"] and account["provisioned"])
                and self.journal.bot_current(self.poll_key, self.account_id, self._binding)
            )
        except Exception:
            return False

    def binding(self):
        return self._binding if self.current(self._binding) else None

    def provider_message_id(self, _operation):
        # Unlike RCS the native ID is assigned only after submission.
        return None

    def accepted_receipt(self, operation):
        return self.journal.receipt(operation, self._binding)

    def next_send_at(self):
        return self.journal.next_send_at(self.account_id, self.route_key)

    def pending_pacing_delay(self):
        with self.store.read_db() as db:
            row = db.execute(
                "SELECT MIN(due) FROM tasks WHERE account_id=? AND kind='sms' AND state='waiting' AND error='telegram-pacing-deferred' AND json_extract(args,'$.messages_binding')=?",
                (self.account_id, self._binding),
            ).fetchone()
            if row[0] is None:
                return None
            return max(0, row[0] - self.store.clock())

    def close(self):
        self.client.close()

    def receive(self, *_args):
        return "refused"  # No unauthenticated local or public ingress entry.

    def delivery(self, *_args):
        return "refused"  # Bot API has no delivery callback for this contract.

    def poll_once(self, *, wait=15):
        binding = self.binding()
        if binding is None:
            raise ProviderError("telegram-route-expired")
        nonce = self.journal.lease(self.poll_key)
        if nonce is None:
            raise ProviderError("telegram-poller-busy")

        def current():
            return self.current(binding) and self.journal.live_lease(self.poll_key, nonce)

        outcomes = []
        try:
            offset = self.journal.cursor(self.account_id, binding)
            updates = self.client.poll(offset, wait=wait, current=current)
            for update in updates:
                if not current():
                    break
                incoming = update.incoming
                if incoming is not None:
                    event_id = "telegram:" + identity(self.route_key, str(incoming.message_id))
                    self.journal.record_reply(
                        self.account_id, binding, self.route_key, event_id, incoming, current
                    )
                    outcome = self.store.receive(
                        self.account_id,
                        event_id,
                        incoming.text,
                        messages_binding=binding,
                        source_current=lambda: self.current(binding),
                        source_owner=self.owner,
                        telegram_sent_at=incoming.sent_at,
                    )
                    if outcome == "refused":
                        # Unknown/refused persistence is not acknowledged to Telegram.
                        break
                    outcomes.append(outcome)
                else:
                    outcomes.append("filtered")
                # Offset is advanced only after the durable shared receipt or
                # deliberate source-identity filter. Crash replay is idempotent.
                if not self.journal.advance(
                    self.account_id, binding, offset, update.update_id, self.poll_key, nonce
                ):
                    raise ProviderError("telegram-cursor-save-unverified")
                offset = update.update_id + 1
            if not self.journal.touch(self.account_id, binding, self.poll_key, nonce):
                raise ProviderError("telegram-cursor-save-unverified")
            return tuple(outcomes)
        finally:
            self.journal.release(self.poll_key, nonce)

    def submit(self, expected, operation, body, authorize):
        if not self.current(expected):
            return False
        reserved = False

        def gated():
            nonlocal reserved
            if not self.current(expected) or not authorize():
                return False
            reserved = self.journal.reserve(self.account_id, expected, operation, body)
            return reserved

        try:
            receipt = self.client.send(body, current=lambda: self.current(expected), authorize=gated)
        except ProviderError as error:
            if reserved:
                self.journal.fail(operation, expected, uncertain=error.uncertain)
            if error.code == "telegram-dispatch-not-authorized" and not reserved:
                return False
            raise
        if not reserved or not self.journal.accepted(operation, expected, receipt):
            self.journal.fail(operation, expected, uncertain=True)
            raise ProviderError("telegram-acceptance-unverified", uncertain=True)
        return True
