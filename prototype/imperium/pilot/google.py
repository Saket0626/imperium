"""Account-scoped Google APIs with durable write receipts and bounded transport.

Provider content never changes permissions. The caller's ``authorized`` function
is rechecked at each network boundary, including refresh and verification.
"""

from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage, Message
from email.parser import BytesParser
from email.utils import getaddresses
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from typing import Callable
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.fernet import Fernet, InvalidToken
import requests

from ..gmail_message import decode_gmail_message
from .contracts import Evidence, ProviderError
from .sqlite_reads import read_connection


GMAIL_READ = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_SEND = "https://www.googleapis.com/auth/gmail.send"
CALENDAR_EVENTS = "https://www.googleapis.com/auth/calendar.events.owned"
CALENDAR_FREEBUSY = "https://www.googleapis.com/auth/calendar.events.freebusy"
IDENTITY_EMAIL = "https://www.googleapis.com/auth/userinfo.email"
SCOPES = ("openid", IDENTITY_EMAIL, GMAIL_READ, GMAIL_SEND, CALENDAR_EVENTS, CALENDAR_FREEBUSY)
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GMAIL_URL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR_URL = "https://www.googleapis.com/calendar/v3"
MAX_RESPONSE = 262144
_MAX_REFRESH_ERROR = 8192
TIMEOUT = (5, 15)
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,1024}\Z")
_MESSAGE_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}\Z")


class InvalidMailDestination(ProviderError):
    def __init__(self):
        super().__init__("invalid-email-address")


def validate_mail_destination(operation, args):
    if operation in ("gmail.send", "gmail.reply"):
        GoogleConnector._address(args.get("to"))


def _schema(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def _string(maximum=2048, **extra):
    return {"type": "string", "minLength": 1, "maxLength": maximum, **extra}


_WINDOW = {"time_min": _string(64), "time_max": _string(64)}
_EVENT = {
    "summary": _string(200),
    "start": _string(64),
    "end": _string(64),
    "timezone": _string(80),
    "description": _string(4000, minLength=0),
    "attendees": {"type": "array", "items": _string(254), "maxItems": 20},
    "send_updates": {"type": "string", "enum": ["all", "none"]},
    "calendar_id": _string(1024),
}
CAPABILITIES = {
    "gmail.search": {
        "description": "Search a bounded page of Gmail messages. Results include headers and coverage.",
        "mutation": False,
        "scopes": [GMAIL_READ],
        "parameters": _schema(
            {"query": _string(512), "max_results": {"type": "integer", "minimum": 1, "maximum": 10}},
            ["query"],
        ),
    },
    "gmail.read": {
        "description": "Read one Gmail message as plain text with provenance and omitted-content warnings.",
        "mutation": False,
        "scopes": [GMAIL_READ],
        "parameters": _schema({"message_id": _string(64)}, ["message_id"]),
    },
    "gmail.send": {
        "description": "Send exact approved plain text to one recipient; verify it in the sent mailbox.",
        "mutation": True,
        "scopes": [GMAIL_READ, GMAIL_SEND],
        "parameters": _schema(
            {"to": _string(254), "subject": _string(200), "body": _string(16000)}, ["to", "subject", "body"]
        ),
    },
    "gmail.reply": {
        "description": "Reply to an exact message. Recipient and subject must match the approved source.",
        "mutation": True,
        "scopes": [GMAIL_READ, GMAIL_SEND],
        "parameters": _schema(
            {"message_id": _string(64), "to": _string(254), "subject": _string(200), "body": _string(16000)},
            ["message_id", "to", "subject", "body"],
        ),
    },
    "calendar.availability": {
        "description": "Read busy intervals for explicitly selected calendars, at most 31 days.",
        "mutation": False,
        "scopes": [CALENDAR_FREEBUSY],
        "parameters": _schema(
            {
                **_WINDOW,
                "calendar_ids": {"type": "array", "items": _string(1024), "minItems": 1, "maxItems": 10},
            },
            ["time_min", "time_max"],
        ),
    },
    "calendar.list": {
        "description": "Read a bounded page of upcoming events from one owned calendar for a briefing.",
        "mutation": False,
        "scopes": [CALENDAR_EVENTS],
        "parameters": _schema({**_WINDOW, "calendar_id": _string(1024)}, ["time_min", "time_max"]),
    },
    "calendar.create": {
        "description": "Create an exact approved event on an owned calendar, with a stable operation ID.",
        "mutation": True,
        "scopes": [CALENDAR_EVENTS],
        "parameters": _schema(_EVENT, ["summary", "start", "end"]),
    },
    "calendar.update": {
        "description": "Update an exact approved owned event only if its reviewed ETag is still current.",
        "mutation": True,
        "scopes": [CALENDAR_EVENTS],
        "parameters": _schema(
            {**_EVENT, "event_id": _string(1024), "etag": _string(256)},
            ["event_id", "etag", "summary", "start", "end", "attendees"],
        ),
    },
}


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _utc(now):
    return datetime.fromtimestamp(now, timezone.utc).isoformat()


def _mail_subject(message: Message) -> str:
    subject = str(message["Subject"])
    if subject.startswith((" ", "\t")):
        # The parser retains the field separator when the value starts on
        # a continuation line. Keep any further whitespace in the subject.
        separator = subject[0]
        fold = ("\r\n" + separator, "\n" + separator)
        if any(name.casefold() == "subject" and raw.startswith(fold) for name, raw in message.raw_items()):
            return subject[1:]
    return subject


def _account_id(value):
    if not isinstance(value, str) or not _ACCOUNT.fullmatch(value):
        raise ProviderError("invalid-account")
    return value


def _require_authorized(authorized):
    try:
        permitted = authorized() is True
    except Exception:
        permitted = False
    if not permitted:
        raise ProviderError("permission-revoked")


@dataclass
class _GoogleAuthority:
    permitted: Callable[[], bool]
    revision: int
    before_write: Callable[[], None] | None = None
    before_submit: Callable[[], None] | None = None

    def __call__(self):
        return self.permitted()


class _GoogleWriteNotStarted(ProviderError):
    """The managed write failed a check before the transport was invoked."""


class GoogleWriteRateLimited(ProviderError):
    """The provider replied with HTTP 429 to the mutation itself."""

    def __init__(self):
        super().__init__("google-rate-limited", retryable=True)


_RETRYABLE_WRITE_STATES = frozenset({"retryable", "rate-limited"})


def _write_failure_state(error):
    if isinstance(error, GoogleWriteRateLimited):
        return "rate-limited"
    if error.retryable and not error.uncertain:
        return "retryable"
    return "not-submitted" if isinstance(error, _GoogleWriteNotStarted) else "uncertain"


def _validate(value, schema):
    kind = schema.get("type")
    if kind == "object":
        if type(value) is not dict or set(value) - set(schema["properties"]):
            raise ProviderError("invalid-arguments")
        if set(schema["required"]) - set(value):
            raise ProviderError("missing-arguments")
        for key, child in value.items():
            _validate(child, schema["properties"][key])
    elif kind == "string":
        if (
            type(value) is not str
            or not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 99999)
            or "\x00" in value
            or any(ord(c) < 32 and c not in "\n\t" for c in value)
        ):
            raise ProviderError("invalid-arguments")
    elif kind == "integer":
        if type(value) is not int or not schema["minimum"] <= value <= schema["maximum"]:
            raise ProviderError("invalid-arguments")
    elif kind == "array":
        if type(value) is not list or not schema.get("minItems", 0) <= len(value) <= schema["maxItems"]:
            raise ProviderError("invalid-arguments")
        for child in value:
            _validate(child, schema["items"])
    if "enum" in schema and value not in schema["enum"]:
        raise ProviderError("invalid-arguments")


class EncryptedTokenStore:
    """Encrypted credentials and action receipts, keyed by VANCE account.

    Local revocation leaves a tombstone. A refresh started before revocation
    cannot overwrite it. The key must be provided from outside this directory.
    Windows access control is inherited from the chosen private directory.
    """

    def __init__(self, directory, key, *, on_revoke=None):
        self.on_revoke = on_revoke
        directory = Path(directory)
        if directory.is_symlink():
            raise ProviderError("unsafe-token-directory")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt":
            directory.chmod(0o700)
        self.path = directory / "google.sqlite"
        if self.path.is_symlink():
            raise ProviderError("unsafe-token-file")
        try:
            self._fernet = Fernet(key.encode("ascii") if isinstance(key, str) else key)
        except (ValueError, TypeError, UnicodeError):
            raise ProviderError("invalid-secret-key") from None
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS connections (
                    account TEXT PRIMARY KEY, revision INTEGER NOT NULL,
                    revoked INTEGER NOT NULL, payload BLOB);
                CREATE TABLE IF NOT EXISTS operations (
                    account TEXT NOT NULL, operation_id TEXT NOT NULL,
                    digest TEXT NOT NULL, state TEXT NOT NULL, payload BLOB,
                    PRIMARY KEY(account, operation_id));
                CREATE TABLE IF NOT EXISTS operation_erasures (
                    account TEXT NOT NULL, operation_id TEXT NOT NULL,
                    PRIMARY KEY(account,operation_id));
            """)
        if os.name != "nt":
            self.path.chmod(0o600)

    @contextmanager
    def _db(self, *, timeout=10):
        db = sqlite3.connect(self.path, timeout=timeout)
        try:
            db.execute("PRAGMA synchronous=FULL")
            with db:
                yield db
        finally:
            db.close()

    def _encode(self, value):
        return self._fernet.encrypt(_json(value).encode("utf-8"))

    def _decode(self, payload):
        try:
            return json.loads(self._fernet.decrypt(payload))
        except (InvalidToken, ValueError, TypeError, UnicodeError):
            raise ProviderError("token-store-locked") from None

    def revision(self, account_id):
        _account_id(account_id)
        with self._db() as db:
            row = db.execute("SELECT revision FROM connections WHERE account=?", (account_id,)).fetchone()
        return row[0] if row else 0

    def revoked_revision(self, account_id, *, timeout=10):
        """Read the current revocation marker without opening credentials."""
        _account_id(account_id)
        with self._db(timeout=timeout) as db:
            row = db.execute(
                "SELECT revision FROM connections WHERE account=? AND revoked=1", (account_id,)
            ).fetchone()
        return row[0] if row else None

    def save(self, account_id, record, *, expected_revision=None):
        _account_id(account_id)
        record = dict(record)
        record.pop("_revision", None)
        if (
            not isinstance(record.get("access_token"), str)
            or not record["access_token"]
            or type(record.get("scopes")) is not list
            or not record.get("subject")
            or not record.get("email")
            or not isinstance(record.get("expires_at"), (int, float))
            or not math.isfinite(record["expires_at"])
        ):
            raise ProviderError("invalid-token-record")
        encrypted = self._encode(record)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT revision FROM connections WHERE account=?", (account_id,)).fetchone()
            revision = row[0] if row else 0
            if expected_revision is not None and expected_revision != revision:
                raise ProviderError("connection-changed")
            db.execute(
                "INSERT OR REPLACE INTO connections VALUES (?,?,0,?)", (account_id, revision + 1, encrypted)
            )
        return revision + 1

    def load(self, account_id, *, timeout=10):
        _account_id(account_id)
        with self._db(timeout=timeout) as db:
            row = db.execute(
                "SELECT revision,revoked,payload FROM connections WHERE account=?", (account_id,)
            ).fetchone()
        if row is None:
            raise ProviderError("google-not-connected")
        if row[1]:
            raise ProviderError("google-revoked")
        record = self._decode(row[2])
        record["_revision"] = row[0]
        return record

    def revoke(self, account_id, *, expected_revision=None):
        _account_id(account_id)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT revision FROM connections WHERE account=?", (account_id,)).fetchone()
            revision = row[0] if row else 0
            if expected_revision is not None and revision != expected_revision:
                return False
            db.execute("INSERT OR REPLACE INTO connections VALUES (?,?,1,NULL)", (account_id, revision + 1))
        if self.on_revoke is not None:
            self.on_revoke(account_id, revision + 1)
        return True

    def erase_operations(self, account_id, operation_ids):
        """Local encrypted receipt-content erasure; durable IDs prevent replay."""
        _account_id(account_id)
        if not all(isinstance(value, str) and 1 <= len(value) <= 128 for value in operation_ids):
            raise ProviderError("invalid-operation-id")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("PRAGMA secure_delete=ON")
            for operation_id in operation_ids:
                db.execute("INSERT OR IGNORE INTO operation_erasures VALUES(?,?)", (account_id, operation_id))
                db.execute(
                    "UPDATE operations SET state='erased',payload=NULL WHERE account=? AND operation_id=?",
                    (account_id, operation_id),
                )

    def erased(self, account_id, operation_id):
        with self._db() as db:
            return bool(
                db.execute(
                    "SELECT 1 FROM operation_erasures WHERE account=? AND operation_id=?",
                    (account_id, operation_id),
                ).fetchone()
            )

    def unsent_operation_ids(self, account_id, operation_ids):
        """Read terminal no-send proof for erasure without opening credentials."""
        return self._operation_ids_in_state(account_id, operation_ids, "not-submitted")

    def rate_limited_operation_ids(self, account_id, operation_ids):
        """Read saved mutation rejections for exact local operation IDs."""
        return self._operation_ids_in_state(account_id, operation_ids, "rate-limited")

    def _operation_ids_in_state(self, account_id, operation_ids, state):
        _account_id(account_id)
        if not operation_ids:
            return set()
        try:
            with read_connection(self.path, timeout=0) as db:
                return {
                    row[0]
                    for row in db.execute(
                        "SELECT operation_id FROM operations WHERE account=? AND state=? "
                        "AND payload IS NULL AND operation_id IN (SELECT value FROM json_each(?))",
                        (account_id, state, _json(operation_ids)),
                    )
                }
        except sqlite3.OperationalError:
            return set()

    def status(self, account_id, *, timeout=10):
        try:
            record = self.load(account_id, timeout=timeout)
        except ProviderError as error:
            return {"connected": False, "reason": error.code}
        return {
            "connected": True,
            "email": record["email"],
            "subject": record["subject"],
            "scopes": record["scopes"],
            "revision": record["_revision"],
            "expires_at": record["expires_at"],
        }

    def operation(self, account_id, operation_id, digest, *, reserve=False):
        _account_id(account_id)
        if not isinstance(operation_id, str) or not 1 <= len(operation_id) <= 128:
            raise ProviderError("invalid-operation-id")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM operation_erasures WHERE account=? AND operation_id=?",
                (account_id, operation_id),
            ).fetchone():
                raise ProviderError("operation-content-erased")
            row = db.execute(
                "SELECT digest,state,payload FROM operations WHERE account=? AND operation_id=?",
                (account_id, operation_id),
            ).fetchone()
            if row is None and reserve:
                db.execute(
                    "INSERT INTO operations VALUES (?,?,?,'reserved',NULL)",
                    (account_id, operation_id, digest),
                )
                return {"state": "new"}
            if row is None:
                return None
            if row[0] != digest:
                raise ProviderError("operation-id-reused")
            if row[1] == "not-submitted":
                raise ProviderError("operation-not-submitted")
            if reserve and row[1] in _RETRYABLE_WRITE_STATES:
                db.execute(
                    "UPDATE operations SET state='reserved',payload=NULL WHERE account=? AND operation_id=?",
                    (account_id, operation_id),
                )
                return {"state": "new"}
            return {"state": row[1], "payload": self._decode(row[2]) if row[2] else None}

    def write_not_submitted(self, account_id, operation_id, operation, args, subject):
        """Check local proof for exactly the saved operation and Google identity."""
        digest = _digest({"operation": operation, "args": args, "subject": subject})
        try:
            with self._db(timeout=0) as db:
                return (
                    db.execute(
                        "SELECT 1 FROM operations WHERE account=? AND operation_id=? AND digest=? "
                        "AND state='not-submitted' AND payload IS NULL",
                        (account_id, operation_id, digest),
                    ).fetchone()
                    is not None
                )
        except sqlite3.OperationalError:
            return False

    def read_verified_write(self, account_id, operation_id, operation, args):
        """Read an existing verified receipt for the exact currently connected identity."""
        _account_id(account_id)
        capability = CAPABILITIES.get(operation)
        if capability is None or not capability["mutation"]:
            return None
        try:
            with read_connection(self.path, timeout=0) as db:
                row = db.execute(
                    "SELECT o.digest,o.payload,c.payload FROM operations o JOIN connections c ON c.account=o.account "
                    "WHERE o.account=? AND o.operation_id=? AND o.state='verified' AND o.payload IS NOT NULL "
                    "AND c.revoked=0 AND NOT EXISTS (SELECT 1 FROM operation_erasures e "
                    "WHERE e.account=o.account AND e.operation_id=o.operation_id)",
                    (account_id, operation_id),
                ).fetchone()
            if row is None:
                return None
            connection = self._decode(row[2])
            digest = _digest({"operation": operation, "args": args, "subject": connection["subject"]})
            if row[0] != digest or not set(capability["scopes"]).issubset(connection["scopes"]):
                return None
            receipt = self._decode(row[1])
            return receipt if isinstance(receipt, dict) else None
        except (KeyError, TypeError, ValueError, ProviderError, sqlite3.Error):
            return None

    def finish(self, account_id, operation_id, digest, state, payload=None, *, expected_revision=None):
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM operation_erasures WHERE account=? AND operation_id=?",
                (account_id, operation_id),
            ).fetchone():
                return  # A late response cannot recreate erased receipt content.
            if (
                expected_revision is not None
                and not db.execute(
                    "SELECT 1 FROM connections WHERE account=? AND revision=? AND revoked=0",
                    (account_id, expected_revision),
                ).fetchone()
            ):
                raise ProviderError("connection-changed", uncertain=True)
            previous = db.execute(
                "SELECT state FROM operations WHERE account=? AND operation_id=? AND digest=?",
                (account_id, operation_id, digest),
            ).fetchone()
            if previous and previous[0] in {"verified", "not-submitted"}:
                return
            if state in {"not-submitted", "rate-limited"} and (not previous or previous[0] != "reserved"):
                raise ProviderError("google-write-state-changed")
            changed = db.execute(
                "UPDATE operations SET state=?,payload=? WHERE account=? AND operation_id=? AND digest=?",
                (state, self._encode(payload) if payload else None, account_id, operation_id, digest),
            ).rowcount
            if changed != 1:
                raise ProviderError("missing-operation-receipt")


def _unique_json_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate-json-field")
    return result


def _reject_json_constant(_):
    raise ValueError("invalid-json-constant")


def _read_json_body(response, *, mutation=False, refresh_error=False):
    if response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise ProviderError("invalid-google-response", uncertain=mutation)
    limit = _MAX_REFRESH_ERROR if refresh_error else MAX_RESPONSE
    try:
        size = 0
        chunks = []
        started = time.monotonic()
        for chunk in response.iter_content(min(16384, limit)):
            size += len(chunk)
            if size > limit or time.monotonic() - started > 30:
                raise ProviderError("google-response-limit", uncertain=mutation)
            chunks.append(chunk)
        data = json.loads(
            b"".join(chunks),
            object_pairs_hook=_unique_json_object if refresh_error else None,
            parse_constant=_reject_json_constant if refresh_error else None,
        )
        if type(data) is not dict:
            raise ValueError()
        return data
    except (ValueError, UnicodeError, RecursionError):
        raise ProviderError("invalid-google-response", uncertain=mutation) from None


def _read_json(response, *, mutation=False, oauth_refresh=False):
    """Read bounded JSON and expose only fixed provider error categories."""
    try:
        if not 200 <= response.status_code < 300:
            status = response.status_code
            if oauth_refresh and status in {400, 401, 403}:
                try:
                    error = _read_json_body(response, refresh_error=True).get("error")
                except ProviderError:
                    error = None
                if status == 400 and error == "invalid_grant":
                    raise ProviderError("google-reconnect-required")
                if error in ("invalid_client", "deleted_client", "unauthorized_client"):
                    raise ProviderError("google-oauth-client-rejected")
            if status == 401:
                raise ProviderError("google-unauthorized")
            if status == 403:
                raise ProviderError("google-forbidden")
            if status == 404:
                raise ProviderError("google-not-found")
            if status == 409:
                raise ProviderError("google-conflict")
            if status == 412:
                raise ProviderError("calendar-version-changed")
            if status == 429:
                raise ProviderError("google-rate-limited", retryable=True)
            raise ProviderError(
                "google-http-error",
                retryable=status >= 500 and not mutation,
                uncertain=mutation and status >= 500,
            )
        return _read_json_body(response, mutation=mutation)
    finally:
        response.close()


def _request(session, method, url, *, mutation=False, oauth_refresh=False, **kwargs):
    try:
        response = session.request(method, url, timeout=TIMEOUT, allow_redirects=False, stream=True, **kwargs)
        return _read_json(response, mutation=mutation, oauth_refresh=oauth_refresh)
    except requests.RequestException:
        raise ProviderError("google-network-error", retryable=not mutation, uncertain=mutation) from None


def _publication_lock(token_store, account_id):
    from .supervision import RuntimeLock

    return RuntimeLock(Path(token_store.path).with_name(f"publication-{_account_id(account_id)}.lock"))


def publish_google_connection(store, token_store, account_id, record, revision):
    """Fence the journal while publishing a verified connection."""
    lock = _publication_lock(token_store, account_id)
    try:
        if not lock.claim():
            raise ProviderError("google-connection-changing")
        if token_store.revision(account_id) != revision:
            raise ProviderError("connection-changed")
        publication_id = secrets.token_hex(16)
        store.begin_google_connection_change(account_id, publication_id)
        try:
            token_store.save(
                account_id, record | {"_publication_id": publication_id}, expected_revision=revision
            )
        except ProviderError as error:
            if error.code == "connection-changed":
                # A failed comparison leaves the previous connection as it was.
                store.finish_google_connection_change(account_id, publication_id)
            raise
        if not store.finish_google_connection_change(account_id, publication_id):
            raise ProviderError("google-connection-changing")
    finally:
        lock.close()


def recover_google_connection(store, token_store, account_id):
    """Complete a published credential handoff after the publisher exits."""
    lock = _publication_lock(token_store, account_id)
    try:
        if not lock.acquire():
            return False
        publication_id = store.google_connection_change(account_id)
        if publication_id is None:
            return True
        try:
            record = token_store.load(account_id)
        except ProviderError:
            return False
        if record.get("_publication_id") != publication_id:
            return False
        return store.finish_google_connection_change(account_id, publication_id)
    finally:
        lock.close()


def authorize_google(account_id, client_secrets_file, token_store, expected_email=None, *, publish=None):
    """Interactive desktop PKCE login; no credentials or callback URLs printed.

    Start only from the owner-controlled setup CLI. Remote deployment requires
    transferring the encrypted credential database and key through a secret
    channel, or a separately configured web OAuth flow.
    """
    from google_auth_oauthlib import flow as oauth_flow
    from oauthlib.oauth2 import OAuth2Error

    class BoundedInstalledAppFlow(oauth_flow.InstalledAppFlow):
        def fetch_token(self, **kwargs):
            kwargs["timeout"] = TIMEOUT
            return super().fetch_token(**kwargs)

    _account_id(account_id)
    revision = token_store.revision(account_id)
    try:
        config = json.loads(Path(client_secrets_file).read_text(encoding="utf-8-sig"))
        installed = config["installed"]
        if (
            installed["auth_uri"]
            not in {
                "https://accounts.google.com/o/oauth2/auth",
                "https://accounts.google.com/o/oauth2/v2/auth",
            }
            or installed["token_uri"] != TOKEN_URL
        ):
            raise ValueError()
        flow = BoundedInstalledAppFlow.from_client_config(
            config, scopes=SCOPES, autogenerate_code_verifier=True
        )
        flow.oauth2session.trust_env = False
        credentials = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            timeout_seconds=180,
            authorization_prompt_message=None,
            success_message="VANCE received your Google response. Return to VANCE for connection status.",
            access_type="offline",
            prompt="consent",
        )
        granted = flow.oauth2session.token.get("scope")
        scopes = granted.split() if isinstance(granted, str) else granted
        if type(scopes) is not list or not scopes or not all(isinstance(s, str) for s in scopes):
            raise ProviderError("google-scopes-unverified")
        with requests.Session() as session:
            session.trust_env = False
            identity = _request(
                session, "GET", USERINFO_URL, headers={"Authorization": "Bearer " + credentials.token}
            )
        if (
            identity.get("email_verified") is not True
            or not identity.get("sub")
            or not _EMAIL.fullmatch(identity.get("email", ""))
        ):
            raise ProviderError("google-identity-unverified")
        if expected_email and identity["email"].casefold() != expected_email.casefold():
            raise ProviderError("google-account-mismatch")
        if not credentials.refresh_token:
            raise ProviderError("google-offline-access-missing")
        expiry = credentials.expiry
        if expiry is None:
            raise ProviderError("google-expiry-unverified")
        record = {
            "access_token": credentials.token,
            "refresh_token": credentials.refresh_token,
            "client_id": installed["client_id"],
            "client_secret": installed.get("client_secret", ""),
            "expires_at": expiry.replace(tzinfo=timezone.utc).timestamp(),
            "scopes": scopes,
            "subject": identity["sub"],
            "email": identity["email"],
        }
        if publish is None:
            token_store.save(account_id, record, expected_revision=revision)
        else:
            publish(record, revision)
        return token_store.status(account_id)
    except ProviderError:
        raise
    except OAuth2Error as error:
        # Only known OAuth error categories leave this boundary. Never pass
        # through provider descriptions, account data or callback URLs.
        code = getattr(error, "error", None)
        if code == "access_denied":
            raise ProviderError("google-authorization-denied") from None
        raise ProviderError("google-authorization-failed") from None
    except Exception as error:
        timeout_type = getattr(oauth_flow, "WSGITimeoutError", None)
        if isinstance(timeout_type, type) and isinstance(error, timeout_type):
            raise ProviderError("google-authorization-timeout") from None
        raise ProviderError("google-authorization-failed") from None


def revoke_google(account_id, token_store, *, session=None):
    """Owner-initiated disconnect: revoke locally first, then revoke the Google grant."""
    record = token_store.load(account_id)
    token_store.revoke(account_id)
    owned = session is None
    session = session or requests.Session()
    if owned:
        session.trust_env = False
    response = None
    try:
        # Google's revocation contract is HTTP 200, including an empty body.
        # No response entity is needed: stream the headers, then close without
        # reading/logging an unbounded response payload.
        response = session.request(
            "POST",
            "https://oauth2.googleapis.com/revoke",
            data={"token": record.get("refresh_token") or record["access_token"]},
            timeout=TIMEOUT,
            allow_redirects=False,
            stream=True,
        )
        return {
            "locally_revoked": True,
            "provider_revocation": "confirmed" if response.status_code == 200 else "unconfirmed",
        }
    except requests.RequestException:
        return {"locally_revoked": True, "provider_revocation": "unconfirmed"}
    finally:
        if response is not None:
            response.close()
        if owned:
            session.close()


class GoogleConnector:
    def __init__(
        self, account_id, token_store, *, session=None, clock=time.time, connection_ready=lambda: True
    ):
        self.account_id = _account_id(account_id)
        self.tokens = token_store
        self.session = session or requests.Session()
        self._owns_session = session is None
        if self._owns_session:
            self.session.trust_env = False
        self.clock = clock
        self.connection_ready = connection_ready

    def close(self):
        if self._owns_session:
            self.session.close()

    def _require_connection_ready(self):
        if not self.connection_ready():
            raise ProviderError("google-connection-changing")

    def _connection(self, authorized):
        self._require_connection_ready()
        record = self.tokens.load(self.account_id)
        if record["_revision"] != authorized.revision:
            raise ProviderError("connection-changed")
        return record

    def _saved_evidence(self, payload, authorized):
        _require_authorized(authorized)
        self._connection(authorized)
        return Evidence(**payload)

    def _finish_verified(self, operation_id, digest, evidence, authorized):
        try:
            self._require_connection_ready()
            _require_authorized(authorized)
        except ProviderError as error:
            raise ProviderError(error.code, uncertain=True) from None
        self.tokens.finish(
            self.account_id,
            operation_id,
            digest,
            "verified",
            evidence.as_dict(),
            expected_revision=authorized.revision,
        )
        return evidence

    def _credentials(self, scopes, authorized):
        _require_authorized(authorized)
        record = self._connection(authorized)
        if not set(scopes).issubset(set(record["scopes"])):
            raise ProviderError("google-scope-missing")
        if record["expires_at"] > self.clock() + 60:
            return record
        if not record.get("refresh_token"):
            raise ProviderError("google-reconnect-required")
        client_id = record.get("client_id")
        if not isinstance(client_id, str) or not client_id:
            raise ProviderError("google-oauth-client-not-configured")
        _require_authorized(authorized)
        self._require_connection_ready()
        try:
            result = _request(
                self.session,
                "POST",
                TOKEN_URL,
                oauth_refresh=True,
                data={
                    "client_id": client_id,
                    "client_secret": record.get("client_secret", ""),
                    "refresh_token": record["refresh_token"],
                    "grant_type": "refresh_token",
                },
            )
        except ProviderError as error:
            if error.code == "google-reconnect-required" and not self.tokens.revoke(
                self.account_id, expected_revision=record["_revision"]
            ):
                raise ProviderError("connection-changed") from None
            raise
        if not isinstance(result.get("access_token"), str) or not result["access_token"]:
            raise ProviderError("invalid-google-token")
        expires = result.get("expires_in")
        if type(expires) not in (int, float) or not 0 < expires <= 86400:
            raise ProviderError("invalid-google-token")
        if "scope" in result:
            if not isinstance(result["scope"], str):
                raise ProviderError("invalid-google-token")
            record["scopes"] = result["scope"].split()
        if not set(scopes).issubset(record["scopes"]):
            raise ProviderError("google-scope-missing")
        record["access_token"] = result["access_token"]
        record["expires_at"] = self.clock() + expires
        if result.get("refresh_token"):
            record["refresh_token"] = result["refresh_token"]
        _require_authorized(authorized)
        self._require_connection_ready()
        authorized.revision = self.tokens.save(self.account_id, record, expected_revision=record["_revision"])
        return self._connection(authorized)

    def _reserve_write(self, scopes, authorized, operation_id, digest):
        credentials = None
        if authorized.before_write is not None:
            saved = self.tokens.operation(self.account_id, operation_id, digest)
            if saved is not None and saved["state"] not in _RETRYABLE_WRITE_STATES:
                return saved, None
            credentials = self._credentials(scopes, authorized)
            authorized.before_write()
            # Recheck the lease after committing the marker. If a correction
            # fenced it, leave the connector journal without a reservation.
            _require_authorized(authorized)
        return self.tokens.operation(self.account_id, operation_id, digest, reserve=True), credentials

    def _call(self, scopes, authorized, method, url, *, mutation=False, credentials=None, **kwargs):
        try:
            record = self._credentials(scopes, authorized) if credentials is None else credentials
            headers = {"Authorization": "Bearer " + record["access_token"], "Accept": "application/json"}
            headers.update(kwargs.pop("headers", {}))
            self._require_connection_ready()
            if self.tokens.revision(self.account_id) != record["_revision"]:
                raise ProviderError("connection-changed")
            _require_authorized(authorized)
            if mutation and authorized.before_submit is not None:
                authorized.before_submit()
        except ProviderError as error:
            if mutation and (authorized.before_write is not None or authorized.before_submit is not None):
                raise _GoogleWriteNotStarted(error.code, retryable=error.retryable) from None
            raise
        try:
            result = _request(self.session, method, url, mutation=mutation, headers=headers, **kwargs)
        except ProviderError as error:
            if mutation and error.code == "google-rate-limited":
                raise GoogleWriteRateLimited() from None
            if error.code == "google-unauthorized":
                self.tokens.revoke(self.account_id, expected_revision=record["_revision"])
            raise
        if not mutation:
            # A read that crossed a disconnect/correction boundary must not
            # become fresh evidence or a retained verified operation receipt.
            # Write responses still reach their durable acceptance journal first.
            _require_authorized(authorized)
            self._require_connection_ready()
            if self.tokens.revision(self.account_id) != record["_revision"]:
                raise ProviderError("connection-changed")
        return result

    def _evidence(self, operation, external_id, data):
        return Evidence("google", operation, external_id, _utc(self.clock()), data)

    def execute(
        self,
        operation,
        args,
        operation_id,
        authorized: Callable[[], bool],
        *,
        before_write: Callable[[], None] | None = None,
        before_submit: Callable[[], None] | None = None,
        expected_reply_source=None,
        expected_reschedule_source=None,
    ):
        if operation not in CAPABILITIES:
            raise ProviderError("unsupported-capability")
        _validate(args, CAPABILITIES[operation]["parameters"])
        if CAPABILITIES[operation]["mutation"] and self.tokens.erased(self.account_id, operation_id):
            raise ProviderError("operation-content-erased")
        _require_authorized(authorized)
        validate_mail_destination(operation, args)
        authorized = _GoogleAuthority(
            authorized, self.tokens.revision(self.account_id), before_write, before_submit
        )
        identity = self._credentials(CAPABILITIES[operation]["scopes"], authorized)
        digest = _digest({"operation": operation, "args": args, "subject": identity["subject"]})
        if CAPABILITIES[operation]["mutation"]:
            saved = self.tokens.operation(self.account_id, operation_id, digest)
            if saved:
                if saved["state"] == "verified":
                    return self._saved_evidence(saved["payload"], authorized)
                if (
                    operation in ("calendar.create", "calendar.update")
                    and saved["state"] not in _RETRYABLE_WRITE_STATES
                ):
                    return self._reconcile_calendar(
                        operation,
                        args,
                        operation_id,
                        digest,
                        authorized,
                        expected_reschedule_source=expected_reschedule_source,
                    )
        if operation == "gmail.search":
            return self._search(args, authorized)
        if operation == "gmail.read":
            return self._read(args["message_id"], authorized)
        if operation in ("gmail.send", "gmail.reply"):
            return self._send(
                operation, args, operation_id, digest, authorized, expected_reply_source=expected_reply_source
            )
        if operation == "calendar.availability":
            return self._availability(args, authorized)
        if operation == "calendar.list":
            return self._events(args, authorized)
        return self._write_event(
            operation,
            args,
            operation_id,
            digest,
            authorized,
            expected_reschedule_source=expected_reschedule_source,
        )

    def reconcile(
        self,
        operation,
        args,
        operation_id,
        authorized: Callable[[], bool],
        *,
        expected_reply_source=None,
        expected_reschedule_source=None,
    ):
        """Inspect a recorded write without issuing any business mutation.

        In particular, an executor crash before this connector's reservation
        does not permit the recovery path to turn into a fresh send.
        """
        if operation not in CAPABILITIES or not CAPABILITIES[operation]["mutation"]:
            raise ProviderError("unsupported-reconciliation")
        _validate(args, CAPABILITIES[operation]["parameters"])
        _require_authorized(authorized)
        self._require_connection_ready()
        identity = self.tokens.load(self.account_id)
        authorized = _GoogleAuthority(authorized, identity["_revision"])
        digest = _digest({"operation": operation, "args": args, "subject": identity["subject"]})
        saved = self.tokens.operation(self.account_id, operation_id, digest)
        if saved is None:
            raise ProviderError("operation-not-recorded", uncertain=True)
        if saved["state"] == "rate-limited" and saved["payload"] is None:
            # An explicit rejection is local evidence for this exact write.
            # Keep connection and scope checks without refreshing an access token.
            _require_authorized(authorized)
            record = self._connection(authorized)
            if not set(CAPABILITIES[operation]["scopes"]).issubset(record["scopes"]):
                raise ProviderError("google-scope-missing")
            raise ProviderError("operation-rate-limited")
        self._credentials(CAPABILITIES[operation]["scopes"], authorized)
        if saved["state"] == "verified":
            return self._saved_evidence(saved["payload"], authorized)
        if operation in ("gmail.send", "gmail.reply"):
            operation_hash = _digest([self.account_id, operation_id])
            thread_id = None
            if operation == "gmail.reply":
                source = self._get_message(args["message_id"], authorized, format="metadata")
                thread_id = source["threadId"]
                if expected_reply_source is not None:
                    headers = self._headers(source)
                    if _digest(
                        [thread_id, headers.get("message-id", ""), headers.get("references", "").strip()]
                    ) != expected_reply_source.get("source_identity_digest"):
                        raise ProviderError("reply-source-changed", uncertain=True)
            return self._reconcile_mail(
                operation,
                operation_id,
                digest,
                f"<{operation_hash}@vance.invalid>",
                args,
                thread_id,
                authorized,
                expected_reply_source=expected_reply_source,
            )
        return self._reconcile_calendar(
            operation,
            args,
            operation_id,
            digest,
            authorized,
            expected_reschedule_source=expected_reschedule_source,
        )

    def _reconcile_calendar(
        self, operation, args, operation_id, digest, authorized, *, expected_reschedule_source=None
    ):
        operation_hash = _digest([self.account_id, operation_id])
        payload = self._event_payload(args, operation_hash, digest, update=operation == "calendar.update")
        event_id = operation_hash if operation == "calendar.create" else args["event_id"]
        if not _IDENTIFIER.fullmatch(event_id):
            raise ProviderError("invalid-event-id")
        calendar = args.get("calendar_id", "primary")
        url = (
            CALENDAR_URL + "/calendars/" + self._calendar_id(calendar) + "/events/" + quote(event_id, safe="")
        )
        try:
            current = self._call([CALENDAR_EVENTS], authorized, "GET", url)
            self._verify_event(current, payload, event_id)
            self._selected_reschedule_verified(current, expected_reschedule_source)
        except ProviderError as error:
            if error.code in {
                "permission-revoked",
                "google-revoked",
                "google-unauthorized",
                "google-scope-missing",
            }:
                raise
            raise ProviderError("calendar-outcome-unknown", uncertain=True) from None
        evidence = self._evidence(
            operation,
            event_id,
            {
                "calendar_id": calendar,
                "event_id": event_id,
                "etag": current["etag"],
                "summary": current["summary"],
                "start": current["start"],
                "end": current["end"],
                "attendees": current.get("attendees", []),
                "status": "verified-current-event",
                "invitation_delivery": "unknown",
            },
        )
        return self._finish_verified(operation_id, digest, evidence, authorized)

    def current_event_for_date_review(self, previous, authorized):
        """Read the exact previously reviewed event without revisiting its write journal."""
        _validate(previous, CAPABILITIES["calendar.update"]["parameters"])
        event_id, calendar = previous["event_id"], previous.get("calendar_id", "primary")
        if not _IDENTIFIER.fullmatch(event_id):
            raise ProviderError("invalid-event-id")
        authority = _GoogleAuthority(authorized, self.tokens.revision(self.account_id))
        event = self._call(
            [CALENDAR_EVENTS],
            authority,
            "GET",
            CALENDAR_URL
            + "/calendars/"
            + self._calendar_id(calendar)
            + "/events/"
            + quote(event_id, safe=""),
        )
        if event.get("id") != event_id:
            raise ProviderError("invalid-google-response")
        if (
            event.get("status") != "confirmed"
            or event.get("etag") == previous["etag"]
            or event.get("eventType", "default") != "default"
            or event.get("recurrence")
            or event.get("recurringEventId")
            or event.get("locked")
        ):
            raise ProviderError("calendar-fresh-event-needs-manual-review")
        try:
            reviewed_attendees = previous["attendees"]
            reviewed_emails = sorted(self._address(address).casefold() for address in reviewed_attendees)
            current_emails = self._event_attendee_emails(event)
            start, end = event["start"], event["end"]
            zone = start.get("timeZone") or end.get("timeZone") or previous["timezone"]
            if any(point.get("timeZone", zone) != zone for point in (start, end)):
                raise ValueError()
            local = ZoneInfo(zone)
            current = {
                "calendar_id": calendar,
                "event_id": event_id,
                "etag": event["etag"],
                "summary": event["summary"],
                "start": self._instant(start["dateTime"]).astimezone(local).isoformat(),
                "end": self._instant(end["dateTime"]).astimezone(local).isoformat(),
                "timezone": zone,
                "attendees": reviewed_attendees,
                "send_updates": previous.get("send_updates", "none") if reviewed_attendees else "none",
            }
            _validate(current, CAPABILITIES["calendar.update"]["parameters"])
            self._event_payload(current, "", "", update=True)
        except (AttributeError, KeyError, TypeError, ValueError, ProviderError):
            raise ProviderError("calendar-fresh-event-needs-manual-review") from None
        if current_emails != reviewed_emails:
            raise ProviderError("calendar-refresh-guests-changed")
        return current

    def _get_message(self, message_id, authorized, *, format="full"):
        if type(message_id) is not str or not _MESSAGE_IDENTIFIER.fullmatch(message_id):
            raise ProviderError("invalid-message-id")
        result = self._call(
            [GMAIL_READ], authorized, "GET", GMAIL_URL + "/messages/" + message_id, params={"format": format}
        )
        if (
            result.get("id") != message_id
            or not isinstance(result.get("threadId"), str)
            or not _MESSAGE_IDENTIFIER.fullmatch(result["threadId"])
        ):
            raise ProviderError("invalid-google-response")
        return result

    def _read(self, message_id, authorized):
        message = self._get_message(message_id, authorized)
        decoded = decode_gmail_message(_json(message).encode("utf-8"))
        if decoded["status"] != "gmail-message":
            raise ProviderError("gmail-content-unreadable")
        return self._evidence(
            "gmail.read",
            message_id,
            {
                "message": decoded,
                "untrusted_content": True,
                "coverage": decoded["coverage"],
                "attachments_retrieved": False,
            },
        )

    def _search(self, args, authorized):
        result = self._call(
            [GMAIL_READ],
            authorized,
            "GET",
            GMAIL_URL + "/messages",
            params={
                "q": args["query"],
                "maxResults": args.get("max_results", 5),
                "includeSpamTrash": "false",
            },
        )
        rows = result.get("messages", [])
        if type(rows) is not list or len(rows) > args.get("max_results", 5):
            raise ProviderError("invalid-google-response")
        messages = []
        for row in rows:
            if type(row) is not dict or not _MESSAGE_IDENTIFIER.fullmatch(row.get("id", "")):
                raise ProviderError("invalid-google-response")
            value = self._get_message(row["id"], authorized, format="metadata")
            messages.append(
                {
                    "id": value["id"],
                    "thread_id": value["threadId"],
                    "headers": value.get("payload", {}).get("headers", []),
                    "internal_date": value.get("internalDate"),
                }
            )
        return self._evidence(
            "gmail.search",
            None,
            {
                "messages": messages,
                "complete": not bool(result.get("nextPageToken")),
                "untrusted_content": True,
                "query": args["query"],
                "bodies_retrieved": False,
            },
        )

    @staticmethod
    def _address(value):
        if type(value) is not str or not _EMAIL.fullmatch(value) or len(value) > 254:
            raise InvalidMailDestination()
        return value

    @staticmethod
    def _headers(message):
        rows = message.get("payload", {}).get("headers", [])
        if type(rows) is not list or len(rows) > 128:
            raise ProviderError("invalid-message-headers")
        headers = {}
        for row in rows:
            if (
                not isinstance(row, dict)
                or not isinstance(row.get("name"), str)
                or not isinstance(row.get("value"), str)
            ):
                raise ProviderError("invalid-message-headers")
            key = row["name"].casefold()
            if key in {"from", "reply-to", "subject", "message-id", "references"}:
                if key in headers or len(row["value"]) > 2000 or "\r" in row["value"] or "\n" in row["value"]:
                    raise ProviderError("invalid-message-headers")
                headers[key] = row["value"]
        return headers

    def _send(self, operation, args, operation_id, digest, authorized, *, expected_reply_source=None):
        to = self._address(args["to"])
        subject = args["subject"]
        if "\n" in subject or "\r" in subject:
            raise ProviderError("invalid-mail-subject")
        identity = self._credentials([GMAIL_READ, GMAIL_SEND], authorized)
        operation_hash = _digest([self.account_id, operation_id])
        message_id = f"<{operation_hash}@vance.invalid>"
        message = EmailMessage(policy=policy.SMTP)
        message["From"] = self._address(identity["email"])
        message["To"] = to
        message["Subject"] = subject
        message["Message-ID"] = message_id
        message["X-Vance-Operation"] = digest
        # The content digest is shared by identical approved messages. Keep a
        # separate operation identity when Gmail normalizes the RFC Message-ID.
        message["X-Vance-Id"] = operation_hash
        thread_id = None
        if operation == "gmail.reply":
            source = self._get_message(args["message_id"], authorized, format="metadata")
            headers = self._headers(source)
            addresses = getaddresses([headers.get("reply-to", headers.get("from", ""))])
            if len(addresses) != 1:
                raise ProviderError("ambiguous-reply-recipient")
            reply_address = addresses[0][1]
            if self._address(reply_address).casefold() != to.casefold() or headers.get("subject") != subject:
                raise ProviderError("reply-source-changed")
            anchor = headers.get("message-id", "")
            if not re.fullmatch(r"<[^<>\s]{1,500}>", anchor):
                raise ProviderError("reply-message-id-missing")
            references = headers.get("references", "").strip()
            if references and not re.fullmatch(r"(?:<[^<>\s]{1,500}>\s*)+", references):
                raise ProviderError("invalid-reply-references")
            message["In-Reply-To"] = anchor
            message["References"] = (references + " " + anchor).strip()
            thread_id = source["threadId"]
            if expected_reply_source is not None and (
                _digest([thread_id, anchor, references])
                != expected_reply_source.get("source_identity_digest")
            ):
                raise ProviderError("reply-source-changed")
        message.set_content(args["body"])
        serialized = message.as_bytes()
        outgoing_headers = BytesParser(policy=policy.default).parsebytes(serialized, headersonly=True)
        if _mail_subject(outgoing_headers) != subject:
            # Older workers could submit a subject that did not round-trip.
            # Keep any such operation on the read-only recovery path.
            saved = self.tokens.operation(self.account_id, operation_id, digest)
            if saved is not None and saved["state"] not in _RETRYABLE_WRITE_STATES:
                return self._reconcile_mail(
                    operation,
                    operation_id,
                    digest,
                    message_id,
                    args,
                    thread_id,
                    authorized,
                    expected_reply_source=expected_reply_source,
                )
            raise ProviderError("invalid-mail-subject")
        raw = base64.urlsafe_b64encode(serialized).decode("ascii")
        scopes = [GMAIL_READ, GMAIL_SEND]
        saved, credentials = self._reserve_write(scopes, authorized, operation_id, digest)
        if saved["state"] != "new" and saved["state"] not in _RETRYABLE_WRITE_STATES:
            return self._reconcile_mail(
                operation,
                operation_id,
                digest,
                message_id,
                args,
                thread_id,
                authorized,
                expected_reply_source=expected_reply_source,
            )
        payload = {"raw": raw}
        if thread_id:
            payload["threadId"] = thread_id
        try:
            result = self._call(
                scopes,
                authorized,
                "POST",
                GMAIL_URL + "/messages/send",
                mutation=True,
                credentials=credentials,
                json=payload,
            )
        except ProviderError as error:
            self.tokens.finish(
                self.account_id,
                operation_id,
                digest,
                _write_failure_state(error),
            )
            raise
        # Any failure from here occurs after a submission. Never report it as a
        # safe retry, even if the verification GET itself fails transiently.
        receipt = None
        try:
            sent_id = result["id"]
            if type(sent_id) is not str or not _MESSAGE_IDENTIFIER.fullmatch(sent_id):
                raise ProviderError("invalid-message-id")
            receipt = {
                "kind": "gmail-submission",
                "version": 1,
                "message_id": sent_id,
                "operation_hash": operation_hash,
            }
            # Gmail's API ID is immutable; its RFC Message-ID may be rewritten.
            # Persist the accepted API identity before any verification request.
            self.tokens.finish(self.account_id, operation_id, digest, "submitted", receipt)
            evidence = self._verify_mail(
                operation,
                sent_id,
                message_id,
                digest,
                args,
                thread_id,
                authorized,
                operation_hash=operation_hash,
                require_operation_marker=True,
                expected_reply_source=expected_reply_source,
            )
            return self._finish_verified(operation_id, digest, evidence, authorized)
        except (KeyError, TypeError, ProviderError, sqlite3.Error, OSError):
            try:
                self.tokens.finish(self.account_id, operation_id, digest, "uncertain", receipt)
            except (ProviderError, sqlite3.Error, OSError):
                # A durable reservation already exists. Even if this update
                # fails, subsequent execution can only reconcile, never resend.
                pass
            raise ProviderError("gmail-send-unverified", uncertain=True) from None

    def _verify_mail(
        self,
        operation,
        sent_id,
        message_id,
        digest,
        args,
        thread_id,
        authorized,
        *,
        operation_hash=None,
        require_operation_marker=False,
        expected_reply_source=None,
    ):
        sent = self._get_message(sent_id, authorized, format="raw")
        if (
            type(sent.get("labelIds")) is not list
            or "SENT" not in sent["labelIds"]
            or (thread_id and sent["threadId"] != thread_id)
        ):
            raise ProviderError("gmail-send-unverified", uncertain=True)
        try:
            raw = sent["raw"]
            decoded = base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True)
            message = BytesParser(policy=policy.default).parsebytes(decoded)
            # The approved outbound shape is one plain-text message to exactly
            # one recipient. Finding a matching first address/body part is not
            # evidence that no other recipients or attachments were submitted.
            required = (
                "From",
                "To",
                "Subject",
                "Message-ID",
                "X-Vance-Operation",
                "MIME-Version",
                "Content-Type",
                "Content-Transfer-Encoding",
            )
            if any(len(message.get_all(name, [])) != 1 for name in required):
                raise ValueError()
            markers = message.get_all("X-Vance-Id", [])
            if (require_operation_marker and not markers) or (
                markers and (len(markers) != 1 or str(markers[0]).strip() != operation_hash)
            ):
                raise ValueError()
            forbidden = {
                "cc",
                "bcc",
                "reply-to",
                "sender",
                "content-disposition",
                "content-id",
                "content-location",
            }
            if any(name.casefold() in forbidden or name.casefold().startswith("resent-") for name in message):
                raise ValueError()
            parameters = message.get_params() or ()
            if (
                message.defects
                or any(getattr(header, "defects", ()) for header in message.values())
                or message.is_multipart()
                or message.get_content_type() != "text/plain"
                or message.get_content_charset() != "utf-8"
                or message["MIME-Version"] != "1.0"
                or len(parameters) != 2
                or parameters[1][0].casefold() != "charset"
                or str(message["Content-Transfer-Encoding"]).strip().casefold()
                not in {"7bit", "8bit", "base64", "quoted-printable"}
            ):
                raise ValueError()
            for header, expected in (
                ("To", args["to"]),
                ("From", self._connection(authorized)["email"]),
            ):
                addresses = getaddresses([str(message[header])])
                if (
                    addresses is None
                    or len(addresses) != 1
                    or self._address(addresses[0][1]).casefold() != expected.casefold()
                ):
                    raise ValueError()
            reply_headers = {}
            if operation == "gmail.reply":
                source = self._get_message(args["message_id"], authorized, format="metadata")
                source_headers = self._headers(source)
                anchor = source_headers.get("message-id", "")
                references = (source_headers.get("references", "").strip() + " " + anchor).strip()
                if expected_reply_source is not None and (
                    _digest([source["threadId"], anchor, source_headers.get("references", "").strip()])
                    != expected_reply_source.get("source_identity_digest")
                ):
                    raise ValueError()
                reply_headers = {"In-Reply-To": anchor, "References": references}
                if source["threadId"] != sent["threadId"]:
                    raise ValueError()
            for header in ("In-Reply-To", "References"):
                actual = message.get_all(header, [])
                expected = reply_headers.get(header)
                if expected is None:
                    if actual:
                        raise ValueError()
                elif len(actual) != 1 or " ".join(str(actual[0]).split()) != " ".join(expected.split()):
                    raise ValueError()
            expected_body = args["body"].replace("\r\n", "\n")
            if not expected_body.endswith("\n"):
                expected_body += "\n"
            body = message.get_content()
            actual_message_id = str(message["Message-ID"]).strip()
            if (
                not re.fullmatch(r"<[^<>\s]{1,500}>", actual_message_id)
                or (not markers and actual_message_id != message_id)
                or str(message.get("X-Vance-Operation", "")).strip() != digest
                or _mail_subject(message) != args["subject"]
                or type(body) is not str
                or body.replace("\r\n", "\n") != expected_body
                or message.defects
            ):
                raise ValueError()
        except (ValueError, TypeError, KeyError, LookupError, AttributeError, ProviderError):
            raise ProviderError("gmail-send-unverified", uncertain=True) from None
        return self._evidence(
            operation,
            sent_id,
            {
                "to": args["to"],
                "subject": args["subject"],
                "thread_id": sent["threadId"],
                "message_id": actual_message_id,
                "submitted_message_id": message_id,
                "status": "verified-in-sent-mailbox",
                "recipient_delivery": "unknown",
            },
        )

    def _reconcile_mail(
        self,
        operation,
        operation_id,
        digest,
        message_id,
        args,
        thread_id,
        authorized,
        *,
        expected_reply_source=None,
    ):
        operation_hash = _digest([self.account_id, operation_id])
        saved = self.tokens.operation(self.account_id, operation_id, digest)
        if saved is None:
            raise ProviderError("gmail-outcome-unknown", uncertain=True)
        if saved["state"] == "verified":
            return self._saved_evidence(saved["payload"], authorized)
        receipt = saved.get("payload")
        require_operation_marker = receipt is not None
        if receipt is not None:
            if (
                type(receipt) is not dict
                or receipt.get("kind") != "gmail-submission"
                or receipt.get("version") != 1
                or receipt.get("operation_hash") != operation_hash
                or type(receipt.get("message_id")) is not str
                or not _MESSAGE_IDENTIFIER.fullmatch(receipt["message_id"])
            ):
                raise ProviderError("gmail-outcome-unknown", uncertain=True)
            sent_id = receipt["message_id"]
        else:
            # Check the union so a retained RFC ID cannot hide a different
            # matching copy with a rewritten ID. Subject/content are not keys.
            query = f"rfc822msgid:{message_id[1:-1]} OR header:X-Vance-Id:{operation_hash}"
            try:
                result = self._call(
                    [GMAIL_READ],
                    authorized,
                    "GET",
                    GMAIL_URL + "/messages",
                    params={"q": query, "labelIds": "SENT", "maxResults": 2},
                )
            except ProviderError:
                raise ProviderError("gmail-outcome-unknown", uncertain=True) from None
            rows = result.get("messages", [])
            if (
                type(rows) is not list
                or len(rows) != 1
                or type(rows[0]) is not dict
                or result.get("nextPageToken") not in (None, "")
            ):
                raise ProviderError("gmail-outcome-unknown", uncertain=True)
            sent_id = rows[0].get("id")
        try:
            evidence = self._verify_mail(
                operation,
                sent_id,
                message_id,
                digest,
                args,
                thread_id,
                authorized,
                operation_hash=operation_hash,
                require_operation_marker=require_operation_marker,
                expected_reply_source=expected_reply_source,
            )
            return self._finish_verified(operation_id, digest, evidence, authorized)
        except (ProviderError, sqlite3.Error, OSError) as error:
            if isinstance(error, ProviderError) and error.uncertain:
                raise
            raise ProviderError("gmail-outcome-unknown", uncertain=True) from None

    @staticmethod
    def _instant(text):
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError()
            return parsed
        except (ValueError, AttributeError):
            raise ProviderError("invalid-calendar-time") from None

    def _window(self, start, end, *, days=31):
        low, high = self._instant(start), self._instant(end)
        if not 0 < (high - low).total_seconds() <= days * 86400:
            raise ProviderError("invalid-calendar-window")

    @staticmethod
    def _calendar_id(value):
        if type(value) is not str or not 1 <= len(value) <= 1024 or any(ord(c) < 33 for c in value):
            raise ProviderError("invalid-calendar-id")
        return quote(value, safe="")

    def _availability(self, args, authorized):
        self._window(args["time_min"], args["time_max"])
        calendars = args.get("calendar_ids", ["primary"])
        for item in calendars:
            self._calendar_id(item)
        result = self._call(
            [CALENDAR_FREEBUSY],
            authorized,
            "POST",
            CALENDAR_URL + "/freeBusy",
            json={
                "timeMin": args["time_min"],
                "timeMax": args["time_max"],
                "items": [{"id": item} for item in calendars],
                "calendarExpansionMax": 10,
            },
        )
        try:
            covered = (self._instant(result.get("timeMin")), self._instant(result.get("timeMax")))
        except ProviderError:
            raise ProviderError("calendar-coverage-incomplete") from None
        requested = (self._instant(args["time_min"]), self._instant(args["time_max"]))
        if covered != requested:
            raise ProviderError("calendar-coverage-incomplete")
        rows = result.get("calendars")
        if type(rows) is not dict or any(item not in rows for item in calendars):
            raise ProviderError("calendar-coverage-incomplete")
        if any(
            type(rows[item]) is not dict
            or rows[item].get("errors")
            or type(rows[item].get("busy")) is not list
            for item in calendars
        ):
            raise ProviderError("calendar-coverage-incomplete")
        for item in calendars:
            for interval in rows[item]["busy"]:
                if not isinstance(interval, dict):
                    raise ProviderError("invalid-google-response")
                self._window(interval.get("start"), interval.get("end"), days=366)
        return self._evidence(
            "calendar.availability",
            None,
            {
                "calendars": {item: rows[item] for item in calendars},
                "time_min": args["time_min"],
                "time_max": args["time_max"],
                "provider_window": {"time_min": result["timeMin"], "time_max": result["timeMax"]},
                "coverage": "selected-calendars-only",
            },
        )

    def _events(self, args, authorized):
        self._window(args["time_min"], args["time_max"])
        calendar = args.get("calendar_id", "primary")
        result = self._call(
            [CALENDAR_EVENTS],
            authorized,
            "GET",
            CALENDAR_URL + "/calendars/" + self._calendar_id(calendar) + "/events",
            params={
                "timeMin": args["time_min"],
                "timeMax": args["time_max"],
                "maxResults": 50,
                "singleEvents": "true",
                "orderBy": "startTime",
                "showDeleted": "false",
            },
        )
        rows = result.get("items", [])
        if type(rows) is not list or len(rows) > 50 or any(type(row) is not dict for row in rows):
            raise ProviderError("invalid-google-response")
        from .calendar_personal_event import snapshot, digest

        fields = ("id", "etag", "summary", "start", "end", "status", "attendees", "organizer")
        projected = []
        for row in rows:
            item = {key: row[key] for key in fields if key in row}
            eligible = snapshot(row) if calendar == "primary" else None
            if eligible is not None:
                item["personal_reschedule_digest"] = digest(eligible)
            projected.append(item)
        return self._evidence(
            "calendar.list",
            calendar,
            {
                "events": projected,
                "complete": not bool(result.get("nextPageToken")),
                "coverage": "selected-owned-calendar-only",
                "untrusted_content": True,
                "calendar_timezone": result.get("timeZone"),
            },
        )

    def _event_payload(self, args, operation_hash, digest, *, update=False):
        self._window(args["start"], args["end"], days=7)
        zone = args.get("timezone")
        if zone:
            try:
                info = ZoneInfo(zone)
            except (ValueError, ZoneInfoNotFoundError):
                raise ProviderError("invalid-timezone") from None
            for timestamp in (args["start"], args["end"]):
                instant = self._instant(timestamp)
                if instant.astimezone(info).utcoffset() != instant.utcoffset():
                    raise ProviderError("calendar-timezone-mismatch")
        attendees = args.get("attendees", [])
        if len({address.casefold() for address in attendees}) != len(attendees):
            raise ProviderError("duplicate-attendee")
        for address in attendees:
            self._address(address)
        if attendees and args.get("send_updates") != "all":
            raise ProviderError("attendee-notification-approval-required")
        payload = {
            "summary": args["summary"],
            "start": {"dateTime": args["start"]},
            "end": {"dateTime": args["end"]},
            "attendees": [{"email": address} for address in attendees],
            "extendedProperties": {"private": {"vanceOperation": operation_hash, "vanceDigest": digest}},
        }
        if not update or "description" in args:
            payload["description"] = args.get("description", "")
        if zone:
            payload["start"]["timeZone"] = zone
            payload["end"]["timeZone"] = zone
        return payload

    def _event_attendee_emails(self, event):
        attendees = event.get("attendees", [])
        if event.get("attendeesOmitted", False) is not False or type(attendees) is not list:
            raise ValueError()
        if any(
            type(item) is not dict
            or type(item.get("email")) is not str
            or item.get("additionalGuests", 0) != 0
            for item in attendees
        ):
            raise ValueError()
        return sorted(self._address(item["email"]).casefold() for item in attendees)

    def _verify_event(self, event, payload, event_id):
        try:
            if (
                type(event) is not dict
                or event.get("id") != event_id
                or event.get("status") == "cancelled"
                or event.get("summary") != payload["summary"]
                or ("description" in payload and event.get("description", "") != payload["description"])
                or type(event.get("etag")) is not str
                or not event["etag"]
            ):
                raise ValueError()
            expected_private = payload["extendedProperties"]["private"]
            extensions = event.get("extendedProperties", {})
            if type(extensions) is not dict or type(extensions.get("private", {})) is not dict:
                raise ValueError()
            actual_private = extensions.get("private", {})
            if any(actual_private.get(key) != value for key, value in expected_private.items()):
                raise ValueError()
            for field in ("start", "end"):
                if type(event.get(field)) is not dict or self._instant(
                    event[field].get("dateTime")
                ) != self._instant(payload[field]["dateTime"]):
                    raise ValueError()
            if self._event_attendee_emails(event) != self._event_attendee_emails(payload):
                raise ValueError()
        except (ValueError, TypeError, KeyError, AttributeError, ProviderError):
            raise ProviderError("calendar-write-unverified", uncertain=True) from None

    @staticmethod
    def _selected_reschedule_verified(event, expected):
        from .calendar_personal_event import snapshot

        if expected is not None and snapshot(event) is None:
            raise ProviderError("calendar-selected-update-unverified", uncertain=True)

    def _write_event(
        self, operation, args, operation_id, digest, authorized, *, expected_reschedule_source=None
    ):
        from .calendar_personal_event import snapshot, digest as source_digest

        if expected_reschedule_source is not None and (
            operation != "calendar.update"
            or args.get("calendar_id") != "primary"
            or args.get("attendees") != []
            or args.get("send_updates") != "none"
            or "description" in args
        ):
            raise ProviderError("calendar-selected-update-invalid")
        operation_hash = _digest([self.account_id, operation_id])
        payload = self._event_payload(args, operation_hash, digest, update=operation == "calendar.update")
        calendar = args.get("calendar_id", "primary")
        base = CALENDAR_URL + "/calendars/" + self._calendar_id(calendar) + "/events"
        event_id = operation_hash if operation == "calendar.create" else args["event_id"]
        if not _IDENTIFIER.fullmatch(event_id):
            raise ProviderError("invalid-event-id")
        url = base + "/" + quote(event_id, safe="")
        current = None
        try:
            current = self._call([CALENDAR_EVENTS], authorized, "GET", url)
        except ProviderError as error:
            if error.code != "google-not-found" or operation != "calendar.create":
                raise
        extensions = current.get("extendedProperties", {}) if current else {}
        if type(extensions) is not dict or type(extensions.get("private", {})) is not dict:
            raise ProviderError("calendar-write-unverified", uncertain=True)
        private = extensions.get("private", {})
        if current and private.get("vanceOperation") == operation_hash:
            self._verify_event(current, payload, event_id)
            self._selected_reschedule_verified(current, expected_reschedule_source)
        else:
            if operation == "calendar.create" and current:
                raise ProviderError("calendar-id-conflict")
            if operation == "calendar.update" and (
                not current or current.get("id") != event_id or current.get("etag") != args["etag"]
            ):
                raise ProviderError("calendar-version-changed")
            if expected_reschedule_source is not None:
                observed = snapshot(current)
                if observed is None or source_digest(observed) != expected_reschedule_source.get(
                    "source_identity_digest"
                ):
                    raise ProviderError("calendar-selected-source-changed")
            # Preserve unrelated private properties during an update.
            if current:
                payload["extendedProperties"]["private"] = {
                    **private,
                    **payload["extendedProperties"]["private"],
                }
            wire_payload = payload
            if operation == "calendar.update":
                try:
                    same_attendees = self._event_attendee_emails(current) == self._event_attendee_emails(
                        payload
                    )
                except (ValueError, ProviderError):
                    raise ProviderError("calendar-attendees-unverified") from None
                if expected_reschedule_source is not None and not same_attendees:
                    raise ProviderError("calendar-selected-source-changed")
                if same_attendees:
                    # Google replaces arrays supplied in a PATCH. Keep existing RSVP and guest metadata.
                    wire_payload = payload.copy()
                    del wire_payload["attendees"]
            reservation, credentials = self._reserve_write(
                [CALENDAR_EVENTS], authorized, operation_id, digest
            )
            if reservation["state"] == "verified":
                return self._saved_evidence(reservation["payload"], authorized)
            if reservation["state"] != "new":
                # Another worker may have reserved this operation after our initial read.
                return self._reconcile_calendar(
                    operation,
                    args,
                    operation_id,
                    digest,
                    authorized,
                    expected_reschedule_source=expected_reschedule_source,
                )
            if operation == "calendar.create":
                payload["id"] = event_id
            try:
                self._call(
                    [CALENDAR_EVENTS],
                    authorized,
                    "POST" if operation == "calendar.create" else "PATCH",
                    base if operation == "calendar.create" else url,
                    mutation=True,
                    credentials=credentials,
                    json=wire_payload,
                    params={"sendUpdates": args.get("send_updates", "none")},
                    headers={} if operation == "calendar.create" else {"If-Match": args["etag"]},
                )
            except ProviderError as error:
                self.tokens.finish(
                    self.account_id,
                    operation_id,
                    digest,
                    _write_failure_state(error),
                )
                if error.code != "google-conflict" or operation != "calendar.create":
                    raise
            try:
                current = self._call([CALENDAR_EVENTS], authorized, "GET", url)
                self._verify_event(current, payload, event_id)
                self._selected_reschedule_verified(current, expected_reschedule_source)
            except ProviderError:
                self.tokens.finish(self.account_id, operation_id, digest, "uncertain")
                raise ProviderError("calendar-write-unverified", uncertain=True) from None
        self.tokens.operation(self.account_id, operation_id, digest, reserve=True)
        evidence = self._evidence(
            operation,
            event_id,
            {
                "calendar_id": calendar,
                "event_id": event_id,
                "etag": current["etag"],
                "summary": current["summary"],
                "start": current["start"],
                "end": current["end"],
                "attendees": current.get("attendees", []),
                "status": "verified-current-event",
                "invitation_delivery": "unknown",
            },
        )
        return self._finish_verified(operation_id, digest, evidence, authorized)
