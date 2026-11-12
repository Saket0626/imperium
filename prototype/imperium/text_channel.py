"""Local SMS inbox for an explicitly configured and verified phone binding."""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import stat
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


_SHA256 = re.compile(r"[a-f0-9]{64}")
_PHONE = re.compile(r"\+[1-9][0-9]{7,14}")
_RECEIPT = re.compile(r"[A-Za-z0-9_-]{1,128}")
_LINK = re.compile(r"(?i:IMPERIUM LINK) ([A-Za-z0-9_-]{22})")
_LINK_PREFIX = re.compile(r"imperium\s+link(?:\s|$)", re.I)
_STOP = {"stop", "stopall", "unsubscribe", "cancel", "end", "quit", "revoke", "optout"}


def _reply_body_valid(body):
    return (isinstance(body, str) and bool(body.strip()) and len(body) <= 1600
            and not any((ord(char) < 32 and char not in "\r\n\t") or 0xD800 <= ord(char) <= 0xDFFF
                        for char in body))


class TextChannel:
    """A trusted provider adapter verifies and parses its inbound request."""

    def __init__(self, database, *, account, sender, destination, verify, submit=None, authorize=None, verify_delivery=None, profile=None, clock=time.time):
        if (not isinstance(account, str) or not _RECEIPT.fullmatch(account)
                or not all(isinstance(n, str) and _PHONE.fullmatch(n) for n in (sender, destination))
                or sender == destination or not callable(verify) or not callable(clock)
                or (profile is not None and (type(profile) is not str or not _RECEIPT.fullmatch(profile)))
                or (verify_delivery is not None and not callable(verify_delivery))
                or (submit is None) != (authorize is None)
                or (submit is not None and (not callable(submit) or not callable(authorize)))):
            raise ValueError("invalid SMS binding")
        self._database = Path(database)
        self._binding = (account, sender, destination)
        self._verify = verify
        self._submit = submit
        self._authorize = authorize
        self._verify_delivery = verify_delivery
        self._profile = profile
        self._clock = clock
        self._pilot_sha256 = None
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS sms_owner (
                    account TEXT, sender TEXT, destination TEXT, profile TEXT NOT NULL,
                    PRIMARY KEY (account, sender, destination)
                );
                CREATE TABLE IF NOT EXISTS sms_phone_link (
                    account TEXT, sender TEXT, destination TEXT, digest TEXT NOT NULL,
                    started INTEGER NOT NULL, expires INTEGER NOT NULL, proved INTEGER NOT NULL,
                    PRIMARY KEY (account, sender, destination)
                );
                CREATE TABLE IF NOT EXISTS sms_consent (
                    account TEXT, sender TEXT, destination TEXT, enabled INTEGER NOT NULL,
                    PRIMARY KEY (account, sender, destination)
                );
                CREATE TABLE IF NOT EXISTS sms_inbox (
                    account TEXT, sender TEXT, destination TEXT, receipt TEXT, body TEXT,
                    PRIMARY KEY (account, sender, destination, receipt)
                );
                CREATE TABLE IF NOT EXISTS sms_consent_epoch (
                    account TEXT, sender TEXT, destination TEXT, epoch INTEGER NOT NULL,
                    PRIMARY KEY (account, sender, destination)
                );
                CREATE TABLE IF NOT EXISTS sms_delivery_operation (
                    account TEXT, sender TEXT, destination TEXT, operation TEXT, inbound TEXT NOT NULL,
                    PRIMARY KEY (account, sender, destination, operation)
                );
                CREATE TABLE IF NOT EXISTS sms_reply (
                    account TEXT, sender TEXT, destination TEXT, inbound TEXT,
                    approval TEXT NOT NULL, body_sha256 TEXT, status TEXT NOT NULL, provider_receipt TEXT,
                    PRIMARY KEY (account, sender, destination, inbound)
                );
            """)
            connection.execute("BEGIN IMMEDIATE")
            owner = self._owner(connection)
            if owner is not None and owner != self._profile:
                raise ValueError("SMS binding belongs to a different local profile")
            if owner is None and self._profile is not None:
                connection.execute("INSERT INTO sms_owner VALUES (?, ?, ?, ?)", (*self._binding, self._profile))
                # An old unverified consent cannot become a profiled grant.
                self._store_consent(connection, False)
                self._redact_messages(connection)

    @property
    def pilot_sha256(self):
        return self._pilot_sha256

    def _owner(self, connection):
        row = connection.execute(
            "SELECT profile FROM sms_owner WHERE account = ? AND sender = ? AND destination = ?", self._binding,
        ).fetchone()
        return row[0] if row is not None else None

    def _link(self, connection):
        return connection.execute(
            "SELECT digest, started, expires, proved FROM sms_phone_link "
            "WHERE account = ? AND sender = ? AND destination = ?", self._binding,
        ).fetchone()

    def _delete_link(self, connection):
        connection.execute("DELETE FROM sms_phone_link WHERE account = ? AND sender = ? AND destination = ?",
                           self._binding)

    def begin_phone_link(self):
        """Create an expiring challenge for a trusted local setup presenter."""
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if self._profile is None or self._owner(connection) != self._profile or self._enabled(connection):
                return {"status": "texting-link-unavailable"}
            now = int(self._clock())
            link = self._link(connection)
            if link is not None:
                proved_and_current = link[3] and link[1] <= now < link[2]
                if proved_and_current or now < link[1] + 30:
                    return {"status": "texting-link-wait"}
            code = secrets.token_urlsafe(16)
            digest = hashlib.sha256(code.encode("ascii")).hexdigest()
            connection.execute("INSERT OR REPLACE INTO sms_phone_link VALUES (?, ?, ?, ?, ?, ?, 0)",
                               (*self._binding, digest, now, now + 300))
        return {"status": "texting-link-pending", "message": "IMPERIUM LINK " + code,
                "sender": self._binding[1], "destination": self._binding[2], "expires_in": 300}

    @property
    def supports_phone_link(self):
        return self._profile is not None

    @staticmethod
    def _link_proof(link):
        return hashlib.sha256(b"imperium-sms-proof-review-v1:" + link[0].encode("ascii")).hexdigest()

    def phone_link_status(self):
        return self.phone_link_review()["status"]

    def phone_link_review(self):
        """Return the protected approval binding from one current database snapshot."""
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN")
            if self._profile is None or self._owner(connection) != self._profile:
                return {"status": "texting-link-unavailable"}
            if self._enabled(connection):
                return {"status": "texting-enabled"}
            link = self._link(connection)
            if link is None:
                return {"status": "texting-link-unavailable"}
            now = int(self._clock())
            if not link[1] <= now < link[2]:
                return {"status": "texting-link-expired"}
            if not link[3]:
                return {"status": "texting-link-pending"}
            return {"status": "texting-link-proved", "sender": self._binding[1],
                    "destination": self._binding[2], "proof": self._link_proof(link)}

    def _receive_link(self, connection, receipt, body):
        link = self._link(connection)
        match = _LINK.fullmatch(body)
        now = int(self._clock())
        if (link is None or link[3] or not link[1] <= now < link[2] or match is None
                or not hmac.compare_digest(link[0], hashlib.sha256(match[1].encode("ascii")).hexdigest())):
            return "link-ignored"
        inserted = connection.execute("INSERT OR IGNORE INTO sms_inbox VALUES (?, ?, ?, ?, NULL)",
                                      (*self._binding, receipt))
        if not inserted.rowcount:
            return "duplicate"
        connection.execute(
            "UPDATE sms_phone_link SET proved = 1 WHERE account = ? AND sender = ? AND destination = ?",
            self._binding,
        )
        return "link-proved"

    def set_consent(self, enabled, *, proof=None):
        if type(enabled) is not bool:
            raise ValueError("invalid SMS consent")
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if self._owner(connection) != self._profile:
                raise ValueError("SMS profile changed")
            if proof is not None and (not enabled or self._profile is None):
                raise ValueError("phone approval is no longer current")
            if enabled and self._profile is not None:
                if not isinstance(proof, str) or self._enabled(connection):
                    raise ValueError("current phone approval required")
                link = self._link(connection)
                now = int(self._clock())
                if link is None or not link[3] or not link[1] <= now < link[2]:
                    raise ValueError("phone possession proof required")
                if not proof.isascii() or not hmac.compare_digest(self._link_proof(link), proof):
                    raise ValueError("phone approval is no longer current")
                self._delete_link(connection)
            self._store_consent(connection, enabled)
            if not enabled:
                self._redact_messages(connection)

    def _store_consent(self, connection, enabled):
        connection.execute("INSERT OR REPLACE INTO sms_consent VALUES (?, ?, ?, ?)",
                           (*self._binding, enabled))
        if not enabled:
            self._delete_link(connection)
            connection.execute("INSERT INTO sms_consent_epoch VALUES (?, ?, ?, 1) "
                               "ON CONFLICT(account, sender, destination) DO UPDATE SET epoch = epoch + 1",
                               self._binding)

    def _consent_epoch(self, connection):
        row = connection.execute("SELECT epoch FROM sms_consent_epoch WHERE account = ? AND sender = ? "
                                 "AND destination = ?", self._binding).fetchone()
        return row[0] if row is not None else 0

    def _redact_messages(self, connection):
        # Keep receipt IDs to suppress replay after re-consent.
        connection.execute("PRAGMA secure_delete = ON")
        connection.execute("UPDATE sms_inbox SET body = NULL WHERE account = ? AND sender = ? AND destination = ?",
                           self._binding)
        connection.execute("DELETE FROM sms_reply WHERE account = ? AND sender = ? AND destination = ? "
                           "AND status = 'texting-review'", self._binding)

    def _enabled(self, connection):
        return self._owner(connection) == self._profile and connection.execute(
            "SELECT enabled FROM sms_consent WHERE account = ? AND sender = ? AND destination = ?",
            self._binding,
        ).fetchone() == (1,)

    def receive(self, request):
        """Handle only an event returned by the configured provider verifier."""
        event = self._verify(request)
        if not isinstance(event, dict):
            return "refused"
        if tuple(event.get(field) for field in ("account", "sender", "destination")) != self._binding:
            return "refused"
        receipt, body = event.get("receipt"), event.get("body")
        if (not isinstance(receipt, str) or not _RECEIPT.fullmatch(receipt)
                or not isinstance(body, str) or not body.strip() or len(body) > 1600 or "\x00" in body):
            return "refused"
        stop = body.strip().casefold() in _STOP
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if self._owner(connection) != self._profile:
                return "refused"
            enabled = self._enabled(connection)
            if self._profile is not None and _LINK_PREFIX.match(body.strip()):
                return "link-ignored" if enabled else self._receive_link(connection, receipt, body.strip())
            if not enabled and not stop:
                # On a configured pilot, keep only the authenticated receipt for replay suppression.
                if self._profile is not None:
                    connection.execute(
                        "INSERT OR IGNORE INTO sms_inbox VALUES (?, ?, ?, ?, NULL)",
                        (*self._binding, receipt),
                    )
                return "disabled"
            inserted = connection.execute(
                "INSERT OR IGNORE INTO sms_inbox VALUES (?, ?, ?, ?, ?)",
                (*self._binding, receipt, None if stop else body),
            )
            if not inserted.rowcount:
                return "duplicate"
            if stop:
                self._store_consent(connection, False)
                self._redact_messages(connection)
                return "opted-out"
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute(
                "UPDATE sms_inbox SET body = NULL WHERE account = ? AND sender = ? AND destination = ? "
                "AND body IS NOT NULL AND rowid NOT IN (SELECT rowid FROM sms_inbox WHERE account = ? "
                "AND sender = ? AND destination = ? AND body IS NOT NULL ORDER BY rowid DESC LIMIT 30)",
                self._binding * 2,
            )
            connection.execute(
                "DELETE FROM sms_reply WHERE account = ? AND sender = ? AND destination = ? "
                "AND status = 'texting-review' AND inbound IN (SELECT receipt FROM sms_inbox "
                "WHERE account = ? AND sender = ? AND destination = ? AND body IS NULL)",
                self._binding * 2,
            )
        return "accepted"

    def reconcile_delivery(self, request):
        """Apply an authenticated terminal carrier outcome for one known submission."""
        if self._verify_delivery is None:
            return "refused"
        event = self._verify_delivery(request)
        if not isinstance(event, dict):
            return "refused"
        account, recipient, sender = self._binding
        if event == {"status": "ignored", "account": account}:
            return "ignored"
        if (event.get("account"), event.get("sender"), event.get("recipient")) != (account, sender, recipient):
            return "refused"
        receipt, status = event.get("receipt"), event.get("status")
        operation = event.get("operation")
        if operation is not None and (not isinstance(operation, str) or not _RECEIPT.fullmatch(operation)):
            return "refused"
        if not isinstance(receipt, str) or not _RECEIPT.fullmatch(receipt):
            return "refused"
        if status not in ("delivered", "undelivered"):
            return "refused"
        outcome = "texting-delivered" if status == "delivered" else "texting-undelivered"
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if self._owner(connection) != self._profile:
                return "refused"
            operation_row = None
            if operation is not None:
                operation_row = connection.execute(
                    "SELECT inbound FROM sms_delivery_operation WHERE account = ? AND sender = ? "
                    "AND destination = ? AND operation = ?", (*self._binding, operation),
                ).fetchone()
                if operation_row is None:
                    return "refused"
            operation_inbound = operation_row[0] if operation_row is not None else None
            rows = connection.execute(
                "SELECT inbound, status, provider_receipt FROM sms_reply "
                "WHERE account = ? AND sender = ? AND destination = ? "
                "AND (provider_receipt = ? OR inbound = ?) LIMIT 2",
                (*self._binding, receipt, operation_inbound),
            ).fetchall()
            if len(rows) != 1:
                return "refused"
            inbound, current, expected_receipt = rows[0]
            if ((operation_inbound is not None and operation_inbound != inbound)
                    or (expected_receipt is not None and expected_receipt != receipt)):
                return "refused"
            if current == outcome:
                return "duplicate"
            if current not in ("texting-provider-accepted", "texting-reserved", "texting-outcome-unknown"):
                return "refused"
            self._store_outcome(connection, inbound, outcome, receipt)
        return "reconciled"

    def consent_status(self):
        """Return consent for the bound profile and phone pair without reading messages."""
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN")
            return "texting-enabled" if self._enabled(connection) else "texting-disabled"

    def retention_summary(self):
        """Return an aggregate for this local SMS binding."""
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN")
            if self._owner(connection) != self._profile:
                return {"status": "texting-unavailable"}
            count = connection.execute(
                "SELECT COUNT(*) FROM sms_inbox WHERE account = ? AND sender = ? AND destination = ? "
                "AND body IS NOT NULL", self._binding,
            ).fetchone()[0]
            return {"status": "texting-retention", "message_bodies": count}

    def reply_activity(self):
        """Summarize recorded reply outcomes for the enabled local SMS binding."""
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN")
            if not self._enabled(connection):
                return {"status": "texting-disabled"}
            counts = dict(connection.execute(
                "SELECT status, COUNT(*) FROM sms_reply "
                "WHERE account = ? AND sender = ? AND destination = ? GROUP BY status",
                self._binding,
            ))
        return {
            "status": "texting-reply-activity",
            "accepted": counts.get("texting-provider-accepted", 0),
            "delivered": counts.get("texting-delivered", 0),
            "undelivered": counts.get("texting-undelivered", 0),
            "unconfirmed": counts.get("texting-reserved", 0) + counts.get("texting-outcome-unknown", 0),
        }

    def inbox(self):
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN")
            if not self._enabled(connection):
                return {"status": "texting-disabled"}
            rows = connection.execute(
                "SELECT receipt, body FROM sms_inbox WHERE account = ? AND sender = ? AND destination = ? "
                "AND body IS NOT NULL ORDER BY rowid DESC LIMIT 30",
                self._binding,
            )
            messages = []
            for receipt, body in rows:
                message = {"receipt": receipt, "body": body}
                reply = self._reply_row(connection, receipt)
                if reply is not None and reply[2] != "texting-review":
                    message["reply_status"] = self._public_status(reply[2])
                messages.append(message)
            return {"status": "texting-inbox", "can_reply": self._submit is not None, "messages": messages}


    def request_draft(self, inbound):
        """Read one current message for explicit review in the chat composer."""
        if not _RECEIPT.fullmatch(inbound):
            return {"status": "texting-refused"}
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN")
            if not self._enabled(connection):
                return {"status": "texting-disabled"}
            row = connection.execute(
                "SELECT body FROM sms_inbox WHERE account = ? AND sender = ? AND destination = ? "
                "AND receipt = ? AND body IS NOT NULL", (*self._binding, inbound),
            ).fetchone()
            reply = self._reply_row(connection, inbound) if row is not None else None
        if row is None:
            return {"status": "texting-refused"}
        result = {"status": "texting-chat-draft", "inbound": inbound, "body": row[0]}
        if reply is not None and reply[2] != "texting-review":
            result["reply_status"] = self._public_status(reply[2])
        return result

    def _reply_row(self, connection, inbound):
        return connection.execute(
            "SELECT approval, body_sha256, status, provider_receipt FROM sms_reply "
            "WHERE account = ? AND sender = ? AND destination = ? AND inbound = ?",
            (*self._binding, inbound),
        ).fetchone()

    @staticmethod
    def _public_status(status):
        return "texting-outcome-unknown" if status == "texting-reserved" else status

    def _reply_result(self, status, provider_receipt=None):
        result = {"status": status}
        if provider_receipt is not None:
            result["provider_receipt"] = provider_receipt
        return result

    def _has_inbound(self, connection, inbound):
        return connection.execute(
            "SELECT 1 FROM sms_inbox WHERE account = ? AND sender = ? AND destination = ? "
            "AND receipt = ? AND body IS NOT NULL",
            (*self._binding, inbound),
        ).fetchone() is not None

    @staticmethod
    def _reply_digest(body):
        return hashlib.sha256(body.encode("utf-8", errors="surrogatepass")).hexdigest()

    def review_reply(self, inbound, body):
        if self._submit is None:
            return self._reply_result("texting-unavailable")
        if not _RECEIPT.fullmatch(inbound) or not _reply_body_valid(body):
            return self._reply_result("texting-refused")
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if not self._enabled(connection):
                return self._reply_result("texting-disabled")
            if not self._has_inbound(connection, inbound):
                return self._reply_result("texting-refused")
            existing = self._reply_row(connection, inbound)
            if existing is not None and existing[2] != "texting-review":
                return self._reply_result(self._public_status(existing[2]), existing[3])
            approval = secrets.token_urlsafe(24)
            connection.execute("INSERT OR REPLACE INTO sms_reply VALUES (?, ?, ?, ?, ?, ?, 'texting-review', NULL)",
                               (*self._binding, inbound, approval, self._reply_digest(body)))
        return {"status": "texting-review", "approval": approval, "body": body,
                "recipient": self._binding[1], "sending_number": self._binding[2]}

    def cancel_reply(self, inbound, approval):
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("BEGIN IMMEDIATE")
            if self._owner(connection) != self._profile:
                return self._reply_result("texting-refused")
            deleted = connection.execute(
                "DELETE FROM sms_reply WHERE account = ? AND sender = ? AND destination = ? "
                "AND inbound = ? AND approval = ? AND status = 'texting-review'",
                (*self._binding, inbound, approval),
            )
        return self._reply_result("texting-canceled" if deleted.rowcount else "texting-refused")

    def approve_reply(self, inbound, approval, body):
        if self._submit is None:
            return self._reply_result("texting-unavailable")
        with closing(sqlite3.connect(self._database)) as connection, connection:
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("BEGIN IMMEDIATE")
            if not self._enabled(connection):
                return self._reply_result("texting-disabled")
            row = self._reply_row(connection, inbound)
            if row is None or row[0] != approval:
                return self._reply_result("texting-refused")
            if row[2] != "texting-review":
                return self._reply_result(self._public_status(row[2]), row[3])
            if row[1] != self._reply_digest(body) or not self._has_inbound(connection, inbound):
                return self._reply_result("texting-refused")
            account, recipient, sending_number = self._binding
            if self._authorize(account=account, sender=sending_number, recipient=recipient,
                               body=body, operation=approval) is not True:
                return self._reply_result("texting-refused")
            # Commit an uncertain outcome before any external effect. A crash can
            # leave uncertainty, but reopening the database cannot resend it.
            epoch = self._consent_epoch(connection)
            operation = secrets.token_urlsafe(24)
            connection.execute("INSERT INTO sms_delivery_operation VALUES (?, ?, ?, ?, ?)",
                               (*self._binding, operation, inbound))
            self._store_outcome(connection, inbound, "texting-reserved")
        with closing(sqlite3.connect(self._database)) as connection, connection:
            # Serialize the final consent check and submission with opt-out.
            connection.execute("BEGIN IMMEDIATE")
            if not self._enabled(connection) or self._consent_epoch(connection) != epoch:
                self._store_outcome(connection, inbound, "texting-not-submitted")
                return self._reply_result("texting-not-submitted")
            account, recipient, sending_number = self._binding
            try:
                receipt = self._submit(account=account, sender=sending_number, recipient=recipient,
                                       body=body, operation=operation)
            except Exception:
                receipt = None
            if not isinstance(receipt, str) or not _RECEIPT.fullmatch(receipt):
                self._store_outcome(connection, inbound, "texting-outcome-unknown")
                return self._reply_result("texting-outcome-unknown")
            self._store_outcome(connection, inbound, "texting-provider-accepted", receipt)
        return self._reply_result("texting-provider-accepted", receipt)

    def _store_outcome(self, connection, inbound, status, receipt=None):
        connection.execute(
            "UPDATE sms_reply SET body_sha256 = NULL, status = ?, provider_receipt = ? "
            "WHERE account = ? AND sender = ? AND destination = ? AND inbound = ?",
            (status, receipt, *self._binding, inbound),
        )


class TwilioTextAdapter:
    """Map one provisioned SMS pair to account-bound Twilio SDK operations.

    The pilot supplies the SDK's request validator and account-scoped create
    and fetch methods. The caller must use a bounded transport without retries.
    The adapter never receives credentials or starts a public listener.
    """

    _ACCOUNT = re.compile(r"AC[0-9a-fA-F]{32}")
    _MESSAGE = re.compile(r"SM[0-9a-fA-F]{32}")
    _OPERATION = re.compile(r"[A-Za-z0-9_-]{32}")

    def __init__(self, *, account, user_number, service_number, inbound_url, delivery_url,
                 validate, create, fetch):
        from urllib.parse import urlsplit

        def endpoint(url):
            if type(url) is not str or not url.isascii() or any(ord(char) <= 32 for char in url):
                return False
            try:
                parsed = urlsplit(url)
                return (parsed.scheme == "https" and bool(parsed.hostname) and bool(parsed.path)
                        and parsed.username is None and parsed.password is None and "?" not in url and "#" not in url)
            except ValueError:
                return False

        if (not isinstance(account, str) or not self._ACCOUNT.fullmatch(account)
                or not all(isinstance(number, str) and _PHONE.fullmatch(number)
                           for number in (user_number, service_number))
                or user_number == service_number or inbound_url == delivery_url
                or not all(endpoint(url) for url in (inbound_url, delivery_url))
                or not all(callable(method) for method in (validate, create, fetch))):
            raise ValueError("invalid Twilio SMS configuration")
        self._account = account
        self._user = user_number
        self._service = service_number
        self._inbound_url = inbound_url
        self._delivery_url = delivery_url
        self._validate = validate
        self._create = create
        self._fetch = fetch

    def channel(self, database, *, authorize, profile):
        if profile is None:
            raise ValueError("Twilio SMS requires a local profile")
        return TextChannel(database, account=self._account, sender=self._user, destination=self._service,
                           verify=self.verify_inbound, submit=self.submit, authorize=authorize,
                           verify_delivery=self.verify_delivery, profile=profile)

    def _verified_parameters(self, url, params, signature):
        if (type(url) is not str or type(signature) is not str or not signature or len(signature) > 128
                or type(params) is not dict or len(params) > 64
                or any(type(key) is not str or len(key) > 128 or type(value) is not str
                       or len(value) > 4096 for key, value in params.items())):
            return None
        try:
            if self._validate(url, params, signature) is True:
                return params
        except Exception:
            pass
        return None

    def verify_inbound(self, request):
        if type(request) is not tuple or len(request) != 3:
            return None
        url, params, signature = request
        if url != self._inbound_url:
            return None
        event = self._verified_parameters(url, params, signature)
        if (event is None or event.get("AccountSid") != self._account
                or event.get("From") != self._user or event.get("To") != self._service
                or not self._MESSAGE.fullmatch(event.get("MessageSid", ""))):
            return None
        # The signed provider opt-out is a consent event even if media fields are present.
        if event.get("OptOutType") == "STOP":
            body = "STOP"
        elif event.get("NumMedia") == "0":
            body = event.get("Body")
        else:
            return None
        return dict(account=self._account, sender=self._user, destination=self._service,
                    receipt=event["MessageSid"], body=body)

    def _message_matches(self, message):
        return (getattr(message, "account_sid", None) == self._account
                and getattr(message, "from_", None) == self._service
                and getattr(message, "to", None) == self._user
                and getattr(message, "direction", None) == "outbound-api")

    def verify_delivery(self, request):
        if type(request) is not tuple or len(request) != 3:
            return None
        url, params, signature = request
        prefix = self._delivery_url + "?operation="
        if type(url) is not str or not url.startswith(prefix):
            return None
        operation = url[len(prefix):]
        if not self._OPERATION.fullmatch(operation):
            return None
        event = self._verified_parameters(url, params, signature)
        if event is None or event.get("AccountSid") != self._account:
            return None
        receipt, status = event.get("MessageSid", ""), event.get("MessageStatus")
        if not self._MESSAGE.fullmatch(receipt):
            return None
        expected = {"From": self._service, "To": self._user}
        if any(key in event and event[key] != number for key, number in expected.items()):
            return None
        if status in ("accepted", "scheduled", "queued", "sending", "sent"):
            return {"status": "ignored", "account": self._account}
        if status not in ("delivered", "undelivered", "failed"):
            return None
        if any(key not in event for key in expected):
            message = self._fetch(receipt)
            if not self._message_matches(message) or getattr(message, "sid", None) != receipt:
                return None
        return dict(account=self._account, sender=self._service, recipient=self._user, receipt=receipt,
                    operation=operation, status="delivered" if status == "delivered" else "undelivered")

    def submit(self, *, account, sender, recipient, body, operation):
        if ((account, sender, recipient) != (self._account, self._service, self._user)
                or not _reply_body_valid(body) or type(operation) is not str
                or not self._OPERATION.fullmatch(operation)):
            raise ValueError("invalid Twilio SMS submission")
        message = self._create(to=recipient, from_=sender, body=body,
                               status_callback=self._delivery_url + "?operation=" + operation)
        receipt = getattr(message, "sid", None)
        if not self._message_matches(message) or type(receipt) is not str or not self._MESSAGE.fullmatch(receipt):
            return None
        return receipt


class TwilioWebhook:
    """WSGI intake for an independently hosted Twilio relay.

    Mount on the two configured public paths behind the pilot's TLS ingress.
    The signed URL comes from that configuration, never a forwarded host or
    scheme header. This application has no desktop API or outbound route.
    """

    _FORM_LIMIT = 24576
    _FORM_TYPE = re.compile(r"application/x-www-form-urlencoded(?:;[ \t]*charset=utf-8)?", re.I)
    _BAD_ESCAPE = re.compile(rb"%(?![0-9a-fA-F]{2})")
    _OPERATION_QUERY = re.compile(r"operation=[A-Za-z0-9_-]{32}")

    def __init__(self, adapter, channel):
        from urllib.parse import urlsplit

        if (not isinstance(adapter, TwilioTextAdapter) or not isinstance(channel, TextChannel)
                or channel._verify != adapter.verify_inbound
                or channel._verify_delivery != adapter.verify_delivery):
            raise ValueError("invalid SMS webhook binding")
        self._channel = channel
        self._inbound_url = adapter._inbound_url
        self._delivery_url = adapter._delivery_url
        self._inbound_path = urlsplit(self._inbound_url).path
        self._delivery_path = urlsplit(self._delivery_url).path
        if (self._inbound_path == self._delivery_path
                or any(not re.fullmatch(r"/[A-Za-z0-9_/-]+", path)
                       for path in (self._inbound_path, self._delivery_path))):
            raise ValueError("invalid SMS webhook paths")

    def __call__(self, environ, start_response):
        status, content_type, body = self._dispatch(environ)
        headers = [("Content-Length", str(len(body))), ("Cache-Control", "no-store")]
        if content_type is not None:
            headers.append(("Content-Type", content_type))
        if status == "405 Method Not Allowed":
            headers.append(("Allow", "POST"))
        start_response(status, headers)
        return [body] if body else []

    def _dispatch(self, environ):
        path, query = environ.get("PATH_INFO"), environ.get("QUERY_STRING", "")
        if path == self._inbound_path and query == "":
            url, handle, inbound = self._inbound_url, self._channel.receive, True
        elif (path == self._delivery_path and type(query) is str
              and self._OPERATION_QUERY.fullmatch(query)):
            url, handle, inbound = self._delivery_url + "?" + query, self._channel.reconcile_delivery, False
        else:
            return "404 Not Found", None, b""
        if environ.get("REQUEST_METHOD") != "POST":
            return "405 Method Not Allowed", None, b""
        if not self._FORM_TYPE.fullmatch(environ.get("CONTENT_TYPE", "")):
            return "415 Unsupported Media Type", None, b""
        size = environ.get("CONTENT_LENGTH", "")
        if environ.get("HTTP_TRANSFER_ENCODING") or not re.fullmatch(r"[1-9][0-9]{0,7}", size):
            return "400 Bad Request", None, b""
        if int(size) > self._FORM_LIMIT:
            return "413 Payload Too Large", None, b""
        signature = environ.get("HTTP_X_TWILIO_SIGNATURE")
        if not isinstance(signature, str) or not re.fullmatch(r"[A-Za-z0-9+/=]{1,128}", signature):
            return "403 Forbidden", None, b""
        try:
            fields = self._read_form(environ["wsgi.input"], int(size))
        except (ValueError, OSError):
            return "400 Bad Request", None, b""
        try:
            outcome = handle((url, fields, signature))
        except Exception:
            # The carrier may retry a transient failure. Never reflect data.
            return "503 Service Unavailable", None, b""
        if outcome == "refused":
            return "403 Forbidden", None, b""
        if inbound and outcome in ("accepted", "duplicate", "disabled", "opted-out", "link-proved", "link-ignored"):
            return "200 OK", "application/xml; charset=utf-8", b"<Response/>"
        if not inbound and outcome in ("reconciled", "duplicate", "ignored"):
            return "204 No Content", None, b""
        return "503 Service Unavailable", None, b""

    def _read_form(self, stream, length):
        from urllib.parse import parse_qsl

        raw = stream.read(length)
        if len(raw) != length or self._BAD_ESCAPE.search(raw):
            raise ValueError("invalid webhook body")
        fields = {}
        for key, value in parse_qsl(raw.decode("ascii"), keep_blank_values=True, strict_parsing=True,
                                    errors="strict", max_num_fields=64, separator="&"):
            if not key or key in fields or "\x00" in key or "\x00" in value:
                raise ValueError("invalid webhook field")
            fields[key] = value
        return fields


@dataclass(frozen=True)
class SmsPilotBinding:
    """A reviewed, credential-free binding shared by local relay and desktop."""

    profile: str
    account: str
    user_number: str
    service_number: str
    inbound_url: str
    delivery_url: str
    sha256: str

    @classmethod
    def read(cls, raw, expected_sha256):
        if (type(raw) is not bytes or not 1 <= len(raw) <= 4096
                or type(expected_sha256) is not str or not _SHA256.fullmatch(expected_sha256)
                or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), expected_sha256)):
            raise ValueError("invalid SMS pilot digest")

        def unique(pairs):
            value = {}
            for key, item in pairs:
                if key in value:
                    raise ValueError("duplicate SMS pilot field")
                value[key] = item
            return value

        config = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        fields = {"format", "profile", "account", "user_number", "service_number", "inbound_url", "delivery_url"}
        if (type(config) is not dict or set(config) != fields
                or config.pop("format") != "imperium-twilio-pilot-v1"
                or any(type(item) is not str for item in config.values())
                or not _RECEIPT.fullmatch(config["profile"])):
            raise ValueError("invalid SMS pilot binding")
        binding = cls(**config, sha256=expected_sha256)
        # Validate the same phone and URL constraints the actual adapter applies.
        binding._adapter(validate=_unused_pilot_operation, create=_unused_pilot_operation,
                         fetch=_unused_pilot_operation)
        return binding

    @classmethod
    def read_file(cls, path, expected_sha256):
        """Read one explicitly selected private local binding file."""
        path = Path(path)
        if not path.is_absolute() or ".." in path.parts or path.parent.resolve(strict=True) != path.parent:
            raise ValueError("invalid SMS pilot file path")
        with os.fdopen(_private_pilot_file(path, os.O_RDONLY), "rb") as handle:
            return cls.read(handle.read(4097), expected_sha256)

    def _adapter(self, *, validate, create, fetch):
        return TwilioTextAdapter(account=self.account, user_number=self.user_number,
                                 service_number=self.service_number, inbound_url=self.inbound_url,
                                 delivery_url=self.delivery_url, validate=validate, create=create, fetch=fetch)

    def connect(self, state, *, validate, create, fetch, authorize):
        """Open the public relay surface over the reviewed local state."""
        adapter = self._adapter(validate=validate, create=create, fetch=fetch)
        channel = self._open_channel(state, verify=adapter.verify_inbound, submit=adapter.submit,
                                     authorize=authorize, verify_delivery=adapter.verify_delivery)
        return channel, TwilioWebhook(adapter, channel)

    def connect_desktop(self, state, *, submit):
        """Desktop uses the inherited relay for carrier submission."""
        return self._open_channel(state, verify=lambda request: None, submit=submit,
                                  authorize=lambda **fields: True)

    def _open_channel(self, state, **operations):
        state = Path(state)
        if not state.is_absolute() or ".." in state.parts or state.resolve(strict=True) != state:
            raise ValueError("invalid SMS pilot state path")
        info = state.stat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("SMS pilot state must be an owned private directory")
        database = state / "sms-pilot.sqlite3"
        os.close(_private_pilot_file(database, os.O_RDWR | os.O_CREAT))
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("CREATE TABLE IF NOT EXISTS sms_pilot_binding "
                               "(slot INTEGER PRIMARY KEY CHECK (slot = 1), digest TEXT NOT NULL)")
            connection.execute("INSERT OR IGNORE INTO sms_pilot_binding VALUES (1, ?)", (self.sha256,))
            if connection.execute("SELECT digest FROM sms_pilot_binding WHERE slot = 1").fetchone() != (self.sha256,):
                raise ValueError("SMS pilot state belongs to a different reviewed binding")
        channel = TextChannel(database, account=self.account, sender=self.user_number,
                              destination=self.service_number, profile=self.profile, **operations)
        channel._pilot_sha256 = self.sha256
        return channel


def _private_pilot_file(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
            raise ValueError("SMS pilot file must be owned and private")
    except BaseException:
        os.close(fd)
        raise
    return fd


def _unused_pilot_operation(*args, **kwargs):
    raise RuntimeError("validation-only SMS pilot adapter")
