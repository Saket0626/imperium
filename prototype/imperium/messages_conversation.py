"""Local conversation worker for authenticated Apple Messages adapter events."""

from contextlib import closing
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Optional
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import threading

from .companion import Companion
from .runtime import RuntimeFault


_ID = re.compile(r"[A-Za-z0-9_.:-]{1,160}")
_PROFESSOR_OUTCOME_TEXT = {
    "gmail-accepted": "Gmail accepted the approved email. Delivery has not been confirmed.",
    "gmail-already-accepted": "Gmail previously accepted this exact email. It was not sent again.",
    "gmail-refused": "Gmail refused the approved email.",
    "outcome-unknown": "The Gmail outcome is uncertain. Check Sent before trying again.",
}
_VANCE_ADDRESS = r"(?:hey vance(?:,\s*|\s+))?"
_POLITE_REQUEST_PREFIX = r"(?:(?:please|(?:can|could|would|will) you(?: please)?)\s+)?"
_CALENDAR_REQUEST = re.compile(
    _VANCE_ADDRESS + _POLITE_REQUEST_PREFIX +
    r"(?:(?:show|read|check) (?:my )?google calendar|what(?:['’]s| is) on my google calendar)"
    r"(?: (?:(?:on |for )?(?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2}|today|tomorrow)|(?:for |in )?the next 24 hours))?[.!?]?",
    re.IGNORECASE,
)

_CALENDAR_DAY_FIRST = re.compile(
    _VANCE_ADDRESS + _POLITE_REQUEST_PREFIX + r"show (?P<day>today|tomorrow) on (?:my )?google calendar[.!?]?",
    re.IGNORECASE,
)
_CALENDAR_DATE_REPLY = re.compile(r"(?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2})[.!?]?")
_CALENDAR_CANCEL = re.compile(
    _VANCE_ADDRESS + _POLITE_REQUEST_PREFIX + r"cancel my (?:google )?calendar request[.!?]?",
    re.IGNORECASE,
)
_CALENDAR_CORRECTION = re.compile(
    r"(?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2}|today|tomorrow) instead[.!?]?",
    re.IGNORECASE,
)

_OVERNIGHT_BRIEFING = re.compile(
    r"(?:hey vance[, ]+)?(?:can you tell me )?what happened overnight[.!?]*",
    re.IGNORECASE,
)

_PROFESSOR_CANCEL = re.compile(
    _VANCE_ADDRESS + _POLITE_REQUEST_PREFIX + r"cancel my (?:professor|instructor) email(?: request)?[.!?]?",
    re.IGNORECASE,
)
_PROFESSOR_ADDRESSEE = r"my (?:[^\s\r\n]+ ){0,4}(?:professor|instructor)\b"
_PROFESSOR_REQUEST = re.compile(
    _VANCE_ADDRESS + _POLITE_REQUEST_PREFIX +
    r"(?:(?:help me|I (?:need|want|would like) to)\s+)?"
    rf"(?:(?:email|send (?:an )?email to|(?:draft|write) (?:an )?email (?:to|for)) {_PROFESSOR_ADDRESSEE}|"
    rf"(?:send|draft|write) {_PROFESSOR_ADDRESSEE} (?:an )?email\b|"
    rf"(?:tell {_PROFESSOR_ADDRESSEE}|let {_PROFESSOR_ADDRESSEE} know)(?:\s*:\s*|\s+that\s+)\S)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class MessagesRoute:
    assistant: str
    conversation: str
    participant: str

    def __post_init__(self):
        if not all(type(value) is str and _ID.fullmatch(value)
                   for value in (self.assistant, self.conversation, self.participant)):
            raise ValueError("invalid Messages route")


def messages_route_digest(route):
    """Identify the exact route in private launch metadata and local receipts."""
    if type(route) is not MessagesRoute:
        raise ValueError("invalid Messages route")
    return hashlib.sha256(json.dumps(
        [route.assistant, route.conversation, route.participant], ensure_ascii=False,
    ).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class MessagesEvent:
    route: MessagesRoute
    identifier: str
    text: str
    grant: Optional[str] = None
    sent_at: Optional[float] = None


@dataclass(frozen=True)
class MessagesIngressProof:
    """Metadata resolved by a trusted transport before it reads the text."""

    route: MessagesRoute
    identifier: str
    direction: str
    transport: str
    one_to_one: bool
    grant: str
    read_text: Callable[[], str]
    sent_at: Optional[float] = None


def _valid_message_text(text, limit):
    if type(text) is not str or len(text) > limit or not text.strip():
        return False
    try:
        return len(text.encode("utf-8")) <= limit
    except UnicodeError:
        return False


def messages_ingress_verifier(route, resolve, *, authorized, transport="iMessage"):
    """Adapt authenticated transport metadata to the conversation worker."""
    if (type(route) is not MessagesRoute or not callable(resolve) or not callable(authorized)
            or transport not in ("iMessage", "RCS")):
        raise ValueError("invalid Messages ingress verifier")

    def verify(ingress):
        proof = resolve(ingress)
        if (type(proof) is not MessagesIngressProof or type(proof.route) is not MessagesRoute
                or proof.route != route or type(proof.identifier) is not str
                or not _ID.fullmatch(proof.identifier)
                or type(proof.direction) is not str or proof.direction != "incoming"
                or type(proof.transport) is not str or proof.transport != transport
                or proof.one_to_one is not True
                or type(proof.grant) is not str or not _ID.fullmatch(proof.grant)
                or not callable(proof.read_text)):
            return None
        grant = authorized(route)
        if type(grant) is not str or grant != proof.grant:
            return None
        text = proof.read_text()
        grant = authorized(route)
        if type(grant) is not str or grant != proof.grant:
            return None
        if not _valid_message_text(text, 1024):
            return None
        return MessagesEvent(route, proof.identifier, text, proof.grant, proof.sent_at)

    return verify


@dataclass(frozen=True)
class MessagesOutboundRoute:
    """A transport-resolved endpoint with submission bound to that endpoint."""

    route: MessagesRoute
    transport: str
    one_to_one: bool
    allows_fallback: bool
    send: Callable[[str, str], Optional[bool]]


def messages_outbound_submitter(route, prepare, *, transport="iMessage"):
    """Release the reply only to the exact prepared transport endpoint."""
    if type(route) is not MessagesRoute or not callable(prepare) or transport not in ("iMessage", "RCS"):
        raise ValueError("invalid Messages outbound adapter")

    def submit(destination, grant, identifier, text, authorize):
        if (type(destination) is not MessagesRoute or destination != route
                or type(grant) is not str or not _ID.fullmatch(grant)
                or type(identifier) is not str or not _ID.fullmatch(identifier)
                or not _valid_message_text(text, 2048) or not callable(authorize)):
            return False
        endpoint = prepare(route, grant)
        if (type(endpoint) is not MessagesOutboundRoute
                or type(endpoint.route) is not MessagesRoute or endpoint.route != route
                or type(endpoint.transport) is not str or endpoint.transport != transport
                or endpoint.one_to_one is not True or endpoint.allows_fallback is not False
                or not callable(endpoint.send)):
            return False
        if authorize() is not True:
            return False
        return endpoint.send(identifier, text)

    return submit


@dataclass(frozen=True)
class MessagesIngressResult:
    disposition: str
    retry_later: bool


@dataclass(frozen=True)
class MessagesDelivery:
    route: MessagesRoute
    dispatch_id: str
    status: str
    transport: Optional[str] = None
    native_message_id: Optional[str] = None


@dataclass(frozen=True)
class MessagesCalendarReply:
    route: MessagesRoute
    token: str
    text: str


@dataclass(frozen=True)
class MessagesProfessorReview:
    """Original wording and the live authorization check for the local workflow."""

    event: MessagesEvent
    token: str
    source_current: Callable[[], bool]


class MessagesConversation:
    """Process one explicitly bound conversation with an injected adapter.

    The configured verifier authenticates ingress and returns a MessagesEvent. Authorization
    returns the current grant revision, or None. Submit calls its one-use check
    immediately before dispatch and returns True only for acceptance, False
    for confirmed pre-dispatch refusal, or None for an uncertain outcome.
    Reserve each event durably before inference, including across restart.
    A replay reports the recorded disposition without another submission.
    """

    def __init__(self, database, route, runtime, *, verify, authorized, submit, verify_delivery=None,
                 context_scope=None):
        if (type(route) is not MessagesRoute or not all(map(callable, (verify, authorized, submit)))
                or (verify_delivery is not None and not callable(verify_delivery))):
            raise ValueError("invalid Messages conversation configuration")
        if context_scope is not None and (
                type(context_scope) is not tuple or len(context_scope) != 2
                or type(context_scope[0]) is not str or not _ID.fullmatch(context_scope[0])
                or (context_scope[1] is not None and
                    (type(context_scope[1]) is not str or not _ID.fullmatch(context_scope[1])))):
            raise ValueError("invalid Messages context scope")
        self._context_scope = context_scope
        database = Path(database)
        parent = database.parent
        if not database.is_absolute() or parent.resolve(strict=True) != parent:
            raise ValueError("invalid Messages receipt path")
        info = parent.stat()
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("Messages receipt directory must be private")
        fd = os.open(database, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600
                    or info.st_uid != os.getuid() or info.st_nlink != 1):
                raise ValueError("Messages receipt database must be private")
        finally:
            os.close(fd)
        self._database = database
        self._route = route
        self._companion = Companion(runtime)
        self._verify = verify
        self._authorized = authorized
        self._submit = submit
        self._verify_delivery = verify_delivery
        self._turn = threading.Lock()
        self._closed = threading.Event()
        self._unrecorded_opt_out = threading.Event()
        self._grant = None
        self._calendar_date_prompt_grant = None
        self._calendar_request = None
        self._calendar_reply = None
        self._professor_review = None
        self._professor_token = None
        self._professor_review_enabled = True
        self._calendar_review_enabled = True
        self._route_key = messages_route_digest(route)
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS messages_receipts (
                    route TEXT NOT NULL, event TEXT NOT NULL, body TEXT NOT NULL,
                    disposition TEXT NOT NULL DEFAULT 'outcome-unknown',
                    PRIMARY KEY (route, event)
                )
            """)
            db.execute("""CREATE TABLE IF NOT EXISTS messages_calendar_replies (
                route TEXT NOT NULL, event TEXT NOT NULL, request_token TEXT, grant_digest TEXT, submission TEXT,
                PRIMARY KEY (route, event)
            )""")
            columns = {row[1] for row in db.execute("PRAGMA table_info(messages_calendar_replies)")}
            for column in ("request_token", "grant_digest", "submission"):
                if column not in columns:
                    db.execute(f"ALTER TABLE messages_calendar_replies ADD COLUMN {column} TEXT")
            db.execute("""
                CREATE TABLE IF NOT EXISTS messages_delivery (
                    route TEXT NOT NULL, dispatch TEXT NOT NULL, outcome TEXT, submission TEXT, grant_digest TEXT,
                    outcome_transport TEXT,
                    PRIMARY KEY (route, dispatch)
                )
            """)
            delivery_columns = {column[1] for column in db.execute("PRAGMA table_info(messages_delivery)")}
            if "submission" not in delivery_columns:
                db.execute("ALTER TABLE messages_delivery ADD COLUMN submission TEXT")
            if "grant_digest" not in delivery_columns:
                db.execute("ALTER TABLE messages_delivery ADD COLUMN grant_digest TEXT")
            if "outcome_transport" not in delivery_columns:
                db.execute("ALTER TABLE messages_delivery ADD COLUMN outcome_transport TEXT")
            columns = {column[1] for column in db.execute("PRAGMA table_info(messages_receipts)")}
            if "disposition" not in columns:
                db.execute("ALTER TABLE messages_receipts ADD COLUMN "
                           "disposition TEXT NOT NULL DEFAULT 'outcome-unknown'")
            if "retry_grant" not in columns:
                db.execute("ALTER TABLE messages_receipts ADD COLUMN retry_grant TEXT")
            db.execute("""
                CREATE TABLE IF NOT EXISTS messages_professor_outcomes (
                    route TEXT NOT NULL, event TEXT NOT NULL,
                    PRIMARY KEY (route, event)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS messages_opt_out (
                    route TEXT PRIMARY KEY, grant_digest TEXT, revision TEXT
                )
            """)
            if "revision" not in {column[1] for column in db.execute("PRAGMA table_info(messages_opt_out)")}:
                db.execute("ALTER TABLE messages_opt_out ADD COLUMN revision TEXT")
            db.execute("UPDATE messages_opt_out SET revision = lower(hex(randomblob(16))) WHERE revision IS NULL")

    def close(self):
        """Stop this worker without changing the saved route consent."""
        self._closed.set()
        self._retire_inbound_grant()

    def uses_runtime(self, runtime):
        return self._companion.runtime is runtime

    def bound_to(self, route, workspace):
        """Check the owner's configured route and private state directory."""
        return (not self._closed.is_set() and type(route) is MessagesRoute and route == self._route
                and Path(workspace) == self._database.parent)

    @staticmethod
    def _digest(value):
        return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode("utf-8")).hexdigest()

    def _grant_in_transaction(self, db):
        grant = self._configured_grant()
        if grant is None or self._unrecorded_opt_out.is_set():
            return None
        if db.execute("SELECT 1 FROM messages_opt_out WHERE route = ?",
                      (self._route_key,)).fetchone():
            return None
        return grant

    def _reserve(self, event, grant):
        with closing(sqlite3.connect(self._database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self._grant_in_transaction(db) != grant:
                return "refused"
            existing = self._reserve_receipt(db, event, "outcome-unknown")
            if existing is None:
                db.execute(
                    "UPDATE messages_receipts SET disposition = 'superseded', retry_grant = NULL "
                    "WHERE route = ? AND disposition = 'model-retry'", (self._route_key,),
                )
                return None
            if existing != "duplicate-model-retry":
                return existing
            key = self._route_key, event.identifier
            changed = db.execute(
                "UPDATE messages_receipts SET disposition = 'outcome-unknown', retry_grant = NULL "
                "WHERE route = ? AND event = ? AND retry_grant = ?", (*key, self._digest(grant)),
            ).rowcount
            if changed == 1:
                return "retry-claimed"
            db.execute("UPDATE messages_receipts SET disposition = 'refused', retry_grant = NULL "
                       "WHERE route = ? AND event = ?", key)
            return "refused"

    def _reserve_receipt(self, db, event, disposition):
        body = self._digest(event.text)
        cursor = db.execute("INSERT OR IGNORE INTO messages_receipts (route, event, body, disposition) "
                            "VALUES (?, ?, ?, ?)",
                            (self._route_key, event.identifier, body, disposition))
        if cursor.rowcount:
            return None
        row = db.execute("SELECT body, disposition FROM messages_receipts WHERE route = ? AND event = ?",
                         (self._route_key, event.identifier)).fetchone()
        return "duplicate-" + row[1] if row and row[0] == body else "event-conflict"

    def _has_newer_admission(self, db, event_id):
        return db.execute(
            "SELECT 1 FROM messages_receipts WHERE route = ? AND rowid > "
            "(SELECT rowid FROM messages_receipts WHERE route = ? AND event = ?) "
            "AND disposition != 'opted-out' LIMIT 1",
            (self._route_key, self._route_key, event_id),
        ).fetchone() is not None

    def _finish(self, event, disposition, *, retry_grant=None):
        try:
            with closing(sqlite3.connect(self._database)) as db, db:
                if retry_grant is not None:
                    db.execute("BEGIN IMMEDIATE")
                    grant = self._grant_in_transaction(db)
                    if grant is None or self._digest(grant) != retry_grant:
                        disposition, retry_grant = "refused", None
                    elif self._has_newer_admission(db, event.identifier):
                        disposition, retry_grant = "superseded", None
                changed = db.execute(
                    "UPDATE messages_receipts SET disposition = ?, retry_grant = ? WHERE route = ? AND event = ?",
                    (disposition, retry_grant, self._route_key, event.identifier),
                ).rowcount
                if changed == 1:
                    return disposition
        except sqlite3.Error:
            pass
        self._companion.clear()
        return "outcome-unknown"

    def _configured_grant(self):
        if self._closed.is_set():
            return None
        try:
            grant = self._authorized(self._route)
        except Exception:
            return None
        return grant if not self._closed.is_set() and type(grant) is str and _ID.fullmatch(grant) else None

    def _current_grant(self):
        if self._unrecorded_opt_out.is_set():
            return None
        grant = self._configured_grant()
        if grant is None:
            return None
        try:
            with closing(sqlite3.connect(self._database)) as db:
                opted_out = db.execute("SELECT 1 FROM messages_opt_out WHERE route = ?",
                                       (self._route_key,)).fetchone()
        except sqlite3.Error:
            return None
        if opted_out or self._closed.is_set() or self._unrecorded_opt_out.is_set():
            return None
        return grant

    def _opt_out(self, event):
        grant = self._configured_grant()
        if event.grant is not None and (type(event.grant) is not str or event.grant != grant):
            return "refused"
        try:
            with closing(sqlite3.connect(self._database)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if self._closed.is_set():
                    return "refused"
                if event.grant is not None and self._configured_grant() != grant:
                    return "refused"
                existing = self._reserve_receipt(db, event, "opted-out")
                if existing:
                    return existing
                self._record_opt_out(db, grant)
        except sqlite3.Error:
            self._unrecorded_opt_out.set()
            self._retire_inbound_grant()
            return "receipt-unavailable"
        self._unrecorded_opt_out.clear()
        self._retire_inbound_grant()
        return "opted-out"

    def _record_opt_out(self, db, grant):
        db.execute("INSERT INTO messages_opt_out (route, grant_digest, revision) VALUES (?, ?, ?) "
                   "ON CONFLICT (route) DO UPDATE SET "
                   "grant_digest = COALESCE(excluded.grant_digest, messages_opt_out.grant_digest), "
                   "revision = excluded.revision",
                   (self._route_key, self._digest(grant) if grant else None, secrets.token_hex(16)))

    def pause_route(self, *, human_confirmed):
        """Pause the exact configured route at the trusted local owner's request."""
        if human_confirmed is not True or self._closed.is_set():
            return False
        try:
            grant = self._configured_grant()
            with closing(sqlite3.connect(self._database)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if self._closed.is_set():
                    return False
                self._record_opt_out(db, grant)
        except sqlite3.Error:
            self._unrecorded_opt_out.set()
            self._retire_inbound_grant()
            return False
        self._unrecorded_opt_out.clear()
        self._retire_inbound_grant()
        return True

    def route_status(self):
        if self._closed.is_set() or self._unrecorded_opt_out.is_set():
            return {"phase": "unavailable"}
        grant = self._configured_grant()
        try:
            with closing(sqlite3.connect(self._database)) as db:
                opt_out_query = "SELECT grant_digest, revision FROM messages_opt_out WHERE route = ?"
                route = (self._route_key,)
                stopped = db.execute(opt_out_query, route).fetchone()
                latest = None
                calendar = self._calendar_reply_receipt(db, grant) if grant and not stopped else None
                if grant and self._verify_delivery is not None:
                    latest = db.execute(
                        "SELECT submission, CASE WHEN outcome_transport = 'iMessage' THEN outcome END "
                        "FROM messages_delivery WHERE route = ? AND grant_digest = ? "
                        "ORDER BY rowid DESC LIMIT 1", (self._route_key, self._digest(grant)),
                    ).fetchone()
                if (self._configured_grant() != grant
                        or db.execute(opt_out_query, route).fetchone() != stopped):
                    return {"phase": "unavailable"}
        except sqlite3.Error:
            return {"phase": "unavailable"}
        if self._closed.is_set() or self._unrecorded_opt_out.is_set():
            return {"phase": "unavailable"}
        result = {"phase": "opted-out" if stopped else "enabled" if grant else "unavailable"}
        if stopped and grant and stopped[0] != self._digest(grant):
            result["resume_ticket"] = self._digest([self._route_key, stopped[1], grant])
        if calendar is not None:
            result["latest_calendar_reply"] = calendar
        if latest is not None:
            result["latest_reply"] = {
                "submission": latest[0] or "outcome-unknown",
                "delivery": latest[1] or "unconfirmed",
            }
        return result

    def resume_after_opt_out(self, *, human_confirmed, resume_ticket=None):
        """A trusted local owner may enable a fresh grant after explicit confirmation."""
        if human_confirmed is not True or self._unrecorded_opt_out.is_set():
            return False
        with self._turn:
            grant = self._configured_grant()
            if grant is None:
                return False
            try:
                with closing(sqlite3.connect(self._database)) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    if resume_ticket is not None:
                        stopped = db.execute("SELECT revision FROM messages_opt_out WHERE route = ?",
                                             (self._route_key,)).fetchone()
                        if stopped is None or resume_ticket != self._digest([self._route_key, stopped[0], grant]):
                            return False
                    if self._configured_grant() != grant or self._unrecorded_opt_out.is_set():
                        return False
                    removed = db.execute(
                        "DELETE FROM messages_opt_out WHERE route = ? AND "
                        "(grant_digest IS NULL OR grant_digest != ?)",
                        (self._route_key, self._digest(grant)),
                    ).rowcount
            except sqlite3.Error:
                return False
            if removed:
                self._companion.clear()
                self._retire_professor_review()
                self._grant = None
            return removed == 1

    def limit_owned_reviews(self, *, professor, calendar):
        """Match the reviews available through the current native owner."""
        with self._turn:
            self._professor_review_enabled = professor
            self._calendar_review_enabled = calendar
            if not professor:
                self._retire_professor_review()
            if not calendar:
                self._calendar_request = self._calendar_reply = None
                self._calendar_date_prompt_grant = None

    def _retire_professor_review(self):
        self._professor_review = None
        self._professor_token = None

    def professor_origin_current(self, token):
        """Validate a claimed handoff for a trusted local controller."""
        with self._turn:
            pending = self._professor_review
            if pending is None or type(token) is not str or token != self._professor_token:
                return False
            if self._current_grant() != pending[1]:
                self._retire_professor_review()
                return False
            return True

    def reconcile_delivery(self, ingress):
        """Record a verified terminal result for one previously authorized dispatch."""
        if self._closed.is_set() or self._verify_delivery is None:
            return "refused"
        try:
            event = self._verify_delivery(ingress)
        except Exception:
            return "refused"
        if (self._closed.is_set() or type(event) is not MessagesDelivery or type(event.route) is not MessagesRoute
                or event.route != self._route or type(event.dispatch_id) is not str
                or not _ID.fullmatch(event.dispatch_id) or type(event.status) is not str
                or event.status not in ("delivered", "undelivered")
                or type(event.transport) is not str or event.transport != "iMessage"):
            return "refused"
        try:
            with closing(sqlite3.connect(self._database)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if self._closed.is_set():
                    return "refused"
                key = self._route_key, event.dispatch_id
                row = db.execute(
                    "SELECT outcome, outcome_transport FROM messages_delivery WHERE route = ? AND dispatch = ?", key,
                ).fetchone()
                if self._closed.is_set() or row is None:
                    return "refused"
                if row[0] is not None and row[1] == "iMessage":
                    return "duplicate-" + event.status if row[0] == event.status else "delivery-conflict"
                db.execute("UPDATE messages_delivery SET outcome = ?, outcome_transport = ? WHERE route = ? AND dispatch = ?",
                           (event.status, event.transport, *key))
                return event.status
        except sqlite3.Error:
            return "receipt-unavailable"

    def _dispatch_reply(self, grant, event_id, reply, *, kind, retried=False, source_current=None):
        """Give the transport a one-use authorization check at its send boundary."""
        identifier = kind + ":" + self._digest([self._route_key, event_id])
        checked = False
        permitted = False
        lock = threading.Lock()

        def authorize_dispatch():
            nonlocal checked, permitted
            with lock:
                if checked:
                    return False
                checked = True
                if self._current_grant() != grant or (source_current is not None and source_current() is not True):
                    return False
                if retried or self._verify_delivery is not None:
                    with closing(sqlite3.connect(self._database)) as db, db:
                        db.execute("BEGIN IMMEDIATE")
                        if retried and self._has_newer_admission(db, event_id):
                            return False
                        if self._verify_delivery is not None:
                            reserved = db.execute(
                                "INSERT OR IGNORE INTO messages_delivery (route, dispatch, grant_digest) VALUES (?, ?, ?)",
                                (self._route_key, identifier, self._digest(grant)),
                            ).rowcount
                            if reserved != 1:
                                return False
                        if ((source_current is not None and source_current() is not True)
                                or self._current_grant() != grant):
                            db.rollback()
                            return False
                elif source_current is not None and self._current_grant() != grant:
                    return False
                permitted = True
                return True

        try:
            accepted = self._submit(self._route, grant, identifier, reply, authorize_dispatch)
        except Exception:
            accepted = None
        finally:
            with lock:
                checked = True
        if permitted and accepted is True:
            if self._verify_delivery is not None:
                try:
                    with closing(sqlite3.connect(self._database)) as db, db:
                        db.execute("UPDATE messages_delivery SET submission = 'accepted' "
                                   "WHERE route = ? AND dispatch = ?", (self._route_key, identifier))
                except sqlite3.Error:
                    return "outcome-unknown"
            return "accepted"
        if not permitted and accepted is False:
            return "refused"
        return "outcome-unknown"

    def publish_professor_outcome(self, token, status):
        """Submit at most one status-only reply for this admitted request."""
        reply = _PROFESSOR_OUTCOME_TEXT.get(status) if type(status) is str else None
        if reply is None:
            return "refused"
        with self._turn:
            pending = self._professor_review
            if pending is None or type(token) is not str or token != self._professor_token:
                return "refused"
            event, grant = pending
            if self._current_grant() != grant:
                self._retire_professor_review()
                return "refused"
            try:
                with closing(sqlite3.connect(self._database)) as db, db:
                    cursor = db.execute("INSERT OR IGNORE INTO messages_professor_outcomes VALUES (?, ?)",
                                        (self._route_key, event.identifier))
                    if not cursor.rowcount:
                        return "duplicate"
            except sqlite3.Error:
                return "receipt-unavailable"
        def current():
            return self._professor_review is pending and self._professor_token == token

        disposition = self._dispatch_reply(grant, event.identifier, reply, kind="professor-outcome",
                                           source_current=current)
        if disposition == "refused":
            with self._turn:
                if current():
                    self._retire_professor_review()
        return disposition

    def release_professor_claim(self, token):
        """Invalidate a discarded desktop handoff without losing its pending event."""
        with self._turn:
            if type(token) is not str or token != self._professor_token or self._professor_review is None:
                return False
            if self._current_grant() != self._professor_review[1]:
                self._retire_professor_review()
                return False
            self._professor_token = None
            return True

    def claim_professor_review(self, route, identifier):
        """Claim a single local review. The returned check fences later source reads."""
        with self._turn:
            pending = self._professor_review
            if (pending is None or self._professor_token is not None or type(route) is not MessagesRoute
                    or route != self._route or type(identifier) is not str
                    or identifier != pending[0].identifier):
                return None
            return self._claim_pending_professor_review()

    def claim_pending_professor_review(self):
        """Allow the trusted controller for this route to claim its pending request."""
        with self._turn:
            return self._claim_pending_professor_review()

    def _claim_pending_professor_review(self):
        if self._professor_review is None or self._professor_token is not None:
            return None
        event, grant = self._professor_review
        if self._current_grant() != grant:
            self._retire_professor_review()
            return None
        token = secrets.token_hex(16)
        self._professor_token = token
        return MessagesProfessorReview(event, token, lambda: self.professor_origin_current(token))

    def matches_voice_scope(self, route, scope):
        return self._context_scope is not None and scope == self._context_scope and route == self._route

    def voice_source_revision(self, route, scope):
        if not self.matches_voice_scope(route, scope):
            return None
        return self._current_grant()

    def voice_task(self, route, scope, kind):
        """Project the current pending task without copying chat history or opening a source."""
        if not self.matches_voice_scope(route, scope) or kind not in ("calendar", "professor"):
            return None

        def pending():
            return self._calendar_request if kind == "calendar" else self._professor_review

        with self._turn:
            task = pending()
            if task is None or self._current_grant() != task[1]:
                return None
            if kind == "calendar":
                window = task[0] or "the next 24 hours"
                summary = f"Your Messages request was to review Google Calendar for {window}."
            else:
                summary = "You have a pending professor email review from Messages."
            summary += " Open VANCE to review it. Source access and sending require their own approval."

        def current():
            with self._turn:
                return pending() is task and self._current_grant() == task[1]

        return summary, current

    def prepare_calendar_reply(self, token, text, source_current):
        """Prepare exact text from the trusted Calendar owner for separate send review."""
        if type(text) is not str or not text.strip() or not callable(source_current):
            return None
        try:
            if len(text.encode("utf-8")) > 1024:
                return None
        except UnicodeError:
            return None
        with self._turn:
            request = self._calendar_request
            if request is None or type(token) is not str or token != request[2]:
                return None
            if self._current_grant() != request[1]:
                self._retire_inbound_grant()
                return None
            if source_current() is not True:
                return None
            if self._current_grant() != request[1]:
                self._retire_inbound_grant()
                return None
            review = MessagesCalendarReply(self._route, secrets.token_hex(16), text)
            self._calendar_reply = review, request, source_current
            return review

    def confirm_calendar_reply(self, review, *, human_confirmed):
        """Consume an exact review and send at most one reply for its Messages request."""
        if type(review) is not MessagesCalendarReply or type(human_confirmed) is not bool:
            return "refused"
        with self._turn:
            pending = self._calendar_reply
            if pending is None or pending[0] != review:
                return "refused"
            self._calendar_reply = None
            if not human_confirmed:
                return "canceled"
            _, request, source_current = pending
            _, grant, _, event_id = request

            def current():
                return (self._calendar_request is request and source_current() is True
                        and self._calendar_request is request)

            if self._current_grant() != grant:
                self._retire_inbound_grant()
                return "refused"
            if not current():
                return "refused"
            if self._current_grant() != grant:
                self._retire_inbound_grant()
                return "refused"
            try:
                with closing(sqlite3.connect(self._database)) as db, db:
                    if not db.execute(
                            "INSERT OR IGNORE INTO messages_calendar_replies VALUES (?, ?, ?, ?, ?)",
                            (self._route_key, event_id, request[2], self._digest(grant), "outcome-unknown")).rowcount:
                        return "duplicate"
            except sqlite3.Error:
                return "receipt-unavailable"
        # Keep verified inbound corrections and cancellation responsive during preparation.
        disposition = self._dispatch_reply(grant, event_id, review.text, kind="calendar-reply", source_current=current)
        if disposition == "refused":
            with self._turn:
                if self._calendar_request is request:
                    self._calendar_request = self._calendar_reply = None
        try:
            with closing(sqlite3.connect(self._database)) as db, db:
                db.execute("UPDATE messages_calendar_replies SET submission = ? WHERE route = ? AND event = ?",
                           (disposition, self._route_key, event_id))
        except sqlite3.Error:
            return "outcome-unknown"
        return disposition

    def _calendar_reply_receipt(self, db, grant, token=None):
        query = ("SELECT event, submission FROM messages_calendar_replies "
                 "WHERE route = ? AND grant_digest = ?")
        grant_digest = self._digest(grant)
        fields = (self._route_key, grant_digest)
        if token is not None:
            query += " AND request_token = ?"
            fields += (token,)
        row = db.execute(query + " ORDER BY rowid DESC LIMIT 1", fields).fetchone()
        if row is None or row[1] not in ("accepted", "refused", "outcome-unknown"):
            return None
        delivery = None
        if row[1] != "refused":
            dispatch = "calendar-reply:" + self._digest([self._route_key, row[0]])
            delivery = db.execute("SELECT outcome FROM messages_delivery WHERE route = ? AND dispatch = ? "
                                  "AND grant_digest = ? AND outcome_transport = 'iMessage' "
                                  "AND outcome IN ('delivered', 'undelivered')",
                                  (self._route_key, dispatch, grant_digest)).fetchone()
        return {"submission": row[1], "delivery": delivery[0] if delivery else "unconfirmed"}

    def calendar_reply_outcome(self, token):
        """Look up one exact attempt without preparing or sending another reply."""
        grant = self._current_grant()
        if grant is None or type(token) is not str:
            return {"status": "unavailable"}
        try:
            with closing(sqlite3.connect(self._database)) as db:
                receipt = self._calendar_reply_receipt(db, grant, token)
        except sqlite3.Error:
            return {"status": "unavailable"}
        if receipt is None or self._current_grant() != grant:
            return {"status": "unavailable"}
        return receipt

    def pending_calendar_request(self):
        """Return only the requested read window to the trusted local owner."""
        with self._turn:
            pending = self._calendar_request
            if pending is None or self._current_grant() != pending[1]:
                self._calendar_request = self._calendar_reply = None
                return {"status": "unavailable"}
            return {"status": "review-available", "day": pending[0], "token": pending[2]}

    def receive_from_transport(self, ingress):
        """Report whether the owner should redeliver the exact verified event.

        Model deferrals, failed STOP writes and failed grant-bound ordinary
        reservations can be retried.
        The adapter owns event storage and preserves source order for ordinary
        requests. STOP may be delivered immediately. This result carries no message text.
        """
        disposition = self._receive(ingress, report_receipt_retry=True)
        if disposition == "receipt-write-retry":
            return MessagesIngressResult("receipt-unavailable", True)
        return MessagesIngressResult(disposition, disposition == "model-retry")

    def _retire_inbound_grant(self):
        self._calendar_date_prompt_grant = None
        self._calendar_request = self._calendar_reply = None
        self._companion.clear()
        self._retire_professor_review()
        self._grant = None

    def receive(self, ingress):
        return self._receive(ingress, report_receipt_retry=False)

    def _receive(self, ingress, *, report_receipt_retry):
        if self._closed.is_set():
            return "refused"
        try:
            event = self._verify(ingress)
        except Exception:
            return "refused"
        if (type(event) is not MessagesEvent or type(event.route) is not MessagesRoute or event.route != self._route
                or type(event.identifier) is not str or not _ID.fullmatch(event.identifier)
                or not _valid_message_text(event.text, 1024)):
            return "refused"
        if self._closed.is_set():
            return "refused"
        if event.text.strip().casefold() == "stop":
            disposition = self._opt_out(event)
            if report_receipt_retry and disposition == "receipt-unavailable":
                return "receipt-write-retry"
            return disposition
        with self._turn:
            grant = self._current_grant()
            if grant is None:
                self._retire_inbound_grant()
                return "refused"
            if event.grant is not None and (type(event.grant) is not str or event.grant != grant):
                return "refused"
            if grant != self._grant:
                self._calendar_date_prompt_grant = None
                self._calendar_request = self._calendar_reply = None
                self._companion.clear()
                self._retire_professor_review()
                self._grant = grant
            try:
                existing = self._reserve(event, grant)
            except sqlite3.Error:
                if report_receipt_retry and event.grant is not None:
                    return "receipt-write-retry"
                return "receipt-unavailable"
            if existing and existing != "retry-claimed":
                return existing
            awaiting_date = self._calendar_date_prompt_grant == grant
            self._calendar_date_prompt_grant = None
            text = event.text.strip()
            cancel_calendar = _CALENDAR_CANCEL.fullmatch(text)
            correction = _CALENDAR_CORRECTION.fullmatch(text)
            calendar = _CALENDAR_REQUEST.fullmatch(text) or _CALENDAR_DAY_FIRST.fullmatch(text)
            date_reply = _CALENDAR_DATE_REPLY.fullmatch(text) if awaiting_date else None
            calendar = calendar or date_reply
            calendar_feedback = None
            prompt_for_date = False
            pending = self._calendar_request
            if not self._calendar_review_enabled and (calendar or correction):
                calendar = None
                calendar_feedback = "Google Calendar review is unavailable in this VANCE setup."
            elif cancel_calendar:
                if awaiting_date or (pending is not None and pending[1] == grant):
                    self._calendar_request = self._calendar_reply = None
                    calendar_feedback = "The pending Calendar request was canceled."
                else:
                    calendar_feedback = "There is no pending Calendar request to cancel."
            elif correction:
                if not awaiting_date and (pending is None or pending[1] != grant):
                    calendar_feedback = "Ask for Google Calendar first, then you can correct its date."
                else:
                    calendar = correction
            day = calendar["day"] if calendar else None
            if day is not None:
                try:
                    normalized = day.casefold()
                    if normalized in ("today", "tomorrow"):
                        resolved = date.today() + timedelta(days=int(normalized == "tomorrow"))
                    else:
                        resolved = date.fromisoformat(day)
                    # The reviewed civil-day window also needs the following midnight.
                    resolved + timedelta(days=1)
                    day = resolved.isoformat()
                except (ValueError, OverflowError):
                    calendar = None
                    prompt_for_date = pending is None
                    calendar_feedback = (
                        "That date is invalid. The pending Calendar request stays as it was."
                        if pending is not None and pending[1] == grant else
                        "That date is invalid. Send a valid date in YYYY-MM-DD format."
                    )
            if calendar:
                self._calendar_request = self._calendar_reply = None
            professor = _PROFESSOR_REQUEST.match(text) is not None
            professor_feedback = None
            if professor and not self._professor_review_enabled:
                professor = False
                professor_feedback = "Professor email review is unavailable in this VANCE setup."
            if _PROFESSOR_CANCEL.fullmatch(text):
                pending_professor = self._professor_review
                if pending_professor is not None and pending_professor[1] == grant:
                    self._retire_professor_review()
                    professor_feedback = "The pending professor email review was canceled."
                else:
                    professor_feedback = "There is no pending professor email review to cancel."
            elif professor:
                self._retire_professor_review()
            try:
                if calendar_feedback is not None:
                    reply = calendar_feedback
                elif calendar:
                    reply = (f"Open VANCE to review Google Calendar for {day}. Calendar details stay in the local review."
                             if day is not None else
                             "Open VANCE to review this Google Calendar read. Calendar details stay in the local review.")
                elif professor_feedback is not None:
                    reply = professor_feedback
                elif professor:
                    reply = ("I can start a professor email review from this request. "
                             "Canvas access and any Gmail send require separate approval.")
                elif _OVERNIGHT_BRIEFING.fullmatch(text):
                    reply = ("I haven’t checked overnight news, markets, business records or completed work. "
                             "The local VANCE companion can show your current reviewed planning items.")
                else:
                    reply = self._companion.answer(event.text)["reply"]
            except Exception as error:
                still_authorized = self._current_grant() == grant
                if (still_authorized and type(error) is RuntimeFault
                        and error.args in (("model-not-ready",), ("model-busy",))):
                    return self._finish(event, "model-retry", retry_grant=self._digest(grant))
                if not still_authorized:
                    self._retire_inbound_grant()
                    return self._finish(event, "refused")
                self._companion.clear()
                reply = ("My local assistant could not answer. "
                         "Send your request again to try a new turn.")
            if self._current_grant() != grant:
                self._retire_inbound_grant()
                return self._finish(event, "refused")
            result = self._dispatch_reply(grant, event.identifier, reply, kind="reply",
                                          retried=existing == "retry-claimed")
            if result != "accepted":
                if result == "refused":
                    self._retire_inbound_grant()
                    return self._finish(event, "refused")
                self._companion.clear()
                return result
            disposition = self._finish(event, "accepted")
            if disposition == "accepted":
                if self._current_grant() != grant:
                    self._retire_inbound_grant()
                    return disposition
                if prompt_for_date:
                    self._calendar_date_prompt_grant = grant
                if calendar:
                    self._calendar_request = (day, grant, secrets.token_hex(16), event.identifier)
                if professor:
                    self._professor_review = (event, grant)
                if self._closed.is_set():
                    self._retire_inbound_grant()
            return disposition
