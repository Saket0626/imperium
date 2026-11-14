"""Journaled email submission for an existing user-text draft."""
import base64
from contextlib import closing
from email.message import EmailMessage
from email.policy import SMTP
from http.client import HTTPSConnection
from dataclasses import dataclass
import hashlib
import json
import re
from pathlib import Path
import sqlite3
from threading import Lock
from typing import Optional
from uuid import uuid4

from .source_contacts import _address


# This journal value cannot be a Gmail message ID or a simulated UUID.
_GMAIL_REFUSED = "!gmail-refused"
_GMAIL_REFUSAL_REASONS = {400: "badRequest", 401: "authError", 403: "domainPolicy"}


class _GmailDispatchNotStarted(ValueError):
    """The exact approval failed its final check before any Gmail request."""


class GmailSubmissionRefused(Exception):
    """Gmail supplied a recognized request, credential or policy refusal."""


def _gmail_error_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate Gmail response field")
    return fields


def _gmail_refusal(response):
    reason = _GMAIL_REFUSAL_REASONS.get(response.status)
    if reason is None:
        return False
    content_type = response.getheader("Content-Type", "")
    if content_type.partition(";")[0].strip().lower() != "application/json":
        return False
    try:
        raw = response.read(8193)
        if len(raw) > 8192:
            return False
        packet = json.loads(raw.decode("utf-8"), object_pairs_hook=_gmail_error_fields)
    except (ValueError, RecursionError):
        return False
    error = packet.get("error") if type(packet) is dict else None
    if type(error) is not dict or type(error.get("code")) is not int or error["code"] != response.status:
        return False
    details = error.get("errors")
    return (type(details) is list and bool(details) and
            all(type(row) is dict and row.get("reason") == reason for row in details))


@dataclass(frozen=True)
class Receipt:
    message_id: str
    fingerprint: str


@dataclass(frozen=True)
class SendResult:
    status: str
    fingerprint: str
    receipt: Optional[Receipt] = None


class SimulatedMailProvider:
    """An in-memory outbox. Acceptance and receipt lookup are separate operations."""

    def __init__(self):
        self._lock = Lock()
        self._outbox = {}

    def submit(self, fingerprint, message):
        with self._lock:
            self._outbox[fingerprint] = (
                Receipt(str(uuid4()), fingerprint), message,
            )

    def lookup(self, fingerprint):
        with self._lock:
            item = self._outbox.get(fingerprint)
            return item[0] if item else None


class GmailProvider:
    """Submit once to the Gmail API with a caller-provisioned OAuth token."""

    def __init__(self, sender, token, *, connect=HTTPSConnection, current=None):
        if type(sender) is not str or not _address(sender):
            raise ValueError("invalid Gmail sender")
        if not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,4096}", token):
            raise ValueError("invalid Gmail credential")
        self.sender = sender
        self._token = token
        self._connect = connect
        self._current = current

    def submit(self, fingerprint, message):
        recipient, subject, body = message
        if not _address(recipient):
            raise ValueError("invalid Gmail recipient")
        mail = EmailMessage(policy=SMTP)
        mail["From"] = self.sender
        mail["To"] = recipient
        if subject is not None:
            mail["Subject"] = subject
        mail.set_content(body)
        raw = base64.urlsafe_b64encode(mail.as_bytes()).decode("ascii")
        with closing(self._connect("gmail.googleapis.com", timeout=10)) as connection:
            if self._current is not None and self._current() is not True:
                raise _GmailDispatchNotStarted()
            connection.request(
                "POST", "/gmail/v1/users/me/messages/send", json.dumps({"raw": raw}),
                {"Authorization": "Bearer " + self._token, "Content-Type": "application/json"},
            )
            response = connection.getresponse()
            if response.status != 200:
                if _gmail_refusal(response):
                    raise GmailSubmissionRefused()
                return None
            payload = response.read(65537)
        if len(payload) > 65536:
            return None
        result = json.loads(payload)
        identity = result.get("id") if type(result) is dict else None
        if type(identity) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", identity):
            return Receipt(identity, fingerprint)
        return None

    def lookup(self, fingerprint):
        # Send-only OAuth does not authorize mailbox reads.
        return None


class EmailSend:
    """Persist an attempt before submission. Reconciliation only reads receipts."""

    def __init__(self, journal_path, provider):
        self._journal_path = Path(journal_path)
        self._provider = provider

    sent_status = "gmail-accepted"

    def _connect(self):
        return sqlite3.connect(self._journal_path)

    @staticmethod
    def _message(draft):
        if (type(draft) is not dict or draft.get("status") != "local-draft"
                or draft.get("profile") != "local-user-text-draft-v1"
                or draft.get("subject") is not None
                or draft.get("send_capable") is not False
                or draft.get("account_write") is not False):
            raise ValueError("unsupported draft")
        recipient, body = draft.get("to_claim"), draft.get("body")
        candidate = draft.get("candidate")
        if (type(candidate) is not dict or candidate.get("address_claim") != recipient
                or type(recipient) is not str or type(body) is not str
                or not recipient or not body):
            raise ValueError("invalid draft")
        message = (recipient, None, body)
        fingerprint = hashlib.sha256(
            json.dumps(message, ensure_ascii=True).encode("ascii")
        ).hexdigest()
        return fingerprint, message

    def check_draft(self, draft):
        fingerprint, _ = self._message(draft)
        if not self._journal_path.exists():
            return SendResult("outcome-unknown", fingerprint)
        return self.verify(fingerprint)

    def send(self, draft, *, authorized):
        if authorized is not True:
            raise ValueError("send authorization required")
        fingerprint, message = self._message(draft)
        return self._submit_message(fingerprint, message)

    def _submit_message(self, fingerprint, message, *, report_previous_acceptance=False, sender_scope=None):
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS simulated_sends (
                fingerprint TEXT PRIMARY KEY, message_id TEXT
            )""")
            inserted = db.execute(
                "INSERT OR IGNORE INTO simulated_sends VALUES (?, NULL)", (fingerprint,)
            ).rowcount == 1
            if inserted and sender_scope is not None:
                db.execute("""CREATE TABLE IF NOT EXISTS gmail_activity_scope (
                    fingerprint TEXT PRIMARY KEY, sender_scope TEXT NOT NULL
                )""")
                db.execute("INSERT INTO gmail_activity_scope VALUES (?, ?)", (fingerprint, sender_scope))
        if not inserted:
            previous = self.verify(fingerprint)
            if report_previous_acceptance and previous.status == "gmail-accepted":
                return SendResult("gmail-already-accepted", fingerprint, previous.receipt)
            return previous
        try:
            receipt = self._provider.submit(fingerprint, message)
        except _GmailDispatchNotStarted:
            try:
                with closing(self._connect()) as db, db:
                    if sender_scope is not None and db.execute(
                            "DELETE FROM gmail_activity_scope WHERE fingerprint = ?",
                            (fingerprint,)).rowcount != 1:
                        raise sqlite3.DatabaseError("unused Gmail activity scope was not released")
                    if db.execute("DELETE FROM simulated_sends WHERE fingerprint = ? AND message_id IS NULL",
                                  (fingerprint,)).rowcount != 1:
                        raise sqlite3.DatabaseError("unused Gmail attempt was not released")
            except sqlite3.Error:
                return SendResult("outcome-unknown", fingerprint)
            return SendResult("gmail-not-submitted", fingerprint)
        except GmailSubmissionRefused:
            with closing(self._connect()) as db, db:
                db.execute("UPDATE simulated_sends SET message_id = ? "
                           "WHERE fingerprint = ? AND message_id IS NULL", (_GMAIL_REFUSED, fingerprint))
            return self.verify(fingerprint)
        except Exception:
            return SendResult("outcome-unknown", fingerprint)
        return self._verify(fingerprint, receipt)

    def sender_activity(self, sender_scope):
        """Read counts for scoped Gmail attempts without opening a provider."""
        if type(sender_scope) is not str or not re.fullmatch(r"[a-f0-9]{64}", sender_scope):
            raise ValueError("invalid sender scope")
        counts = {"accepted": 0, "refused": 0, "unconfirmed": 0}
        try:
            self._journal_path.stat()
        except FileNotFoundError:
            return counts
        uri = self._journal_path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gmail_activity_scope'").fetchone() is None:
                return counts
            rows = db.execute(
                "SELECT sends.message_id FROM gmail_activity_scope AS scope "
                "JOIN simulated_sends AS sends ON sends.fingerprint = scope.fingerprint "
                "WHERE scope.sender_scope = ?", (sender_scope,),
            )
            for (identity,) in rows:
                if identity == _GMAIL_REFUSED:
                    counts["refused"] += 1
                elif type(identity) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", identity):
                    counts["accepted"] += 1
                else:
                    counts["unconfirmed"] += 1
        return counts

    def recorded_outcome(self, fingerprint):
        """Read the exact journal entry without creating state or calling a provider."""
        if type(fingerprint) is not str or not re.fullmatch(r"[a-f0-9]{64}", fingerprint):
            raise ValueError("invalid fingerprint")
        try:
            self._journal_path.stat()
        except FileNotFoundError:
            return SendResult("gmail-journal-missing", fingerprint)
        uri = self._journal_path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='simulated_sends'"
            ).fetchone()
            if table is None:
                return SendResult("outcome-unknown", fingerprint)
            rows = db.execute(
                "SELECT message_id FROM simulated_sends WHERE fingerprint=? LIMIT 2", (fingerprint,)
            ).fetchall()
        if not rows:
            return SendResult("gmail-journal-missing", fingerprint)
        if len(rows) != 1:
            return SendResult("outcome-unknown", fingerprint)
        identity, = rows[0]
        if identity == _GMAIL_REFUSED:
            return SendResult("gmail-refused", fingerprint)
        if type(identity) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", identity):
            return SendResult("gmail-already-accepted", fingerprint, Receipt(identity, fingerprint))
        return SendResult("outcome-unknown", fingerprint)

    def verify(self, fingerprint):
        return self._verify(fingerprint, None)

    def _verify(self, fingerprint, receipt):
        """Resolve an existing attempt through the journal or provider lookup."""
        if (type(fingerprint) is not str or len(fingerprint) != 64
                or any(c not in "0123456789abcdef" for c in fingerprint)):
            raise ValueError("invalid fingerprint")
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT message_id FROM simulated_sends WHERE fingerprint = ?", (fingerprint,)
            ).fetchone()
        if row is None:
            return SendResult("outcome-unknown", fingerprint)
        if row[0] == _GMAIL_REFUSED:
            return SendResult("gmail-refused", fingerprint)
        if row[0] is not None:
            return SendResult(self.sent_status, fingerprint, Receipt(row[0], fingerprint))
        try:
            if receipt is None:
                receipt = self._provider.lookup(fingerprint)
            if (type(receipt) is Receipt and receipt.fingerprint == fingerprint
                    and type(receipt.message_id) is str and receipt.message_id
                    and receipt.message_id != _GMAIL_REFUSED):
                with closing(self._connect()) as db, db:
                    db.execute(
                        "UPDATE simulated_sends SET message_id = ? "
                        "WHERE fingerprint = ? AND message_id IS NULL",
                        (receipt.message_id, fingerprint),
                    )
                    message_id = db.execute(
                        "SELECT message_id FROM simulated_sends WHERE fingerprint = ?", (fingerprint,)
                    ).fetchone()[0]
                return SendResult(self.sent_status, fingerprint, Receipt(message_id, fingerprint))
        except Exception:
            pass
        return SendResult("outcome-unknown", fingerprint)


class SimulatedEmailSend(EmailSend):
    sent_status = "simulated-sent"

    def __init__(self, journal_path, provider):
        if not isinstance(provider, SimulatedMailProvider):
            raise TypeError("simulated provider required")
        super().__init__(journal_path, provider)
