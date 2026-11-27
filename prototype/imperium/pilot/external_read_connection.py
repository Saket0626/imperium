"""Protected host-only lifecycle for independently admitted external read grants.

Provider-specific validation and materialization are injected by a trusted
runtime. This module knows neither provider endpoints nor OAuth flows and cannot
grant VANCE action permission. A stage is durable and unreadable before the
shared journal fence runs. Callbacks must be namespace/account/revision-bound,
idempotent, and return the new authoritative namespace admission epoch after
clearing old working copies. No provider traffic occurs here.
"""

from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import time

from cryptography.fernet import Fernet, InvalidToken

from .contracts import ProviderError

_NAMESPACE = re.compile(r"[a-z][a-z0-9-]{0,63}\Z")
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_MAX_COUNTER = 2**63 - 1
_MAX_PLAINTEXT = 16384
_MAX_CIPHERTEXT = 24576


def _counter(value, minimum=0):
    return type(value) is int and minimum <= value <= _MAX_COUNTER


def _account(value):
    if type(value) is not str or not _ACCOUNT.fullmatch(value):
        raise ProviderError("read-grant-account-invalid")
    return value


def _json(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError()
    return result


def _nonfinite(_):
    raise ValueError()


class ExternalReadGrantStore:
    """One namespace's protected CAS, publication and revocation state machine.

    ``validate_credentials(dict)`` returns a closed canonical JSON dictionary
    including ``scopes`` (unique nonempty list) and ``expires_at`` (finite
    timestamp or None); all other fields are provider-specific and encrypted.
    ``current_epoch(account_id)`` returns the eligible owner's admission epoch
    for this namespace, never the shared global task epoch.
    ``materialize(account_id, revision, epoch, credentials)`` returns the typed
    trusted runtime grant. The callbacks are never populated by model data.
    ``on_change(namespace, account_id, expected_epoch, revision, event)`` must
    atomically retire that provider's data/queued work, reject stale events,
    and return the resulting admission epoch (strictly greater than expected).
    """

    def __init__(
        self,
        directory,
        key,
        *,
        namespace,
        validate_credentials,
        materialize,
        current_epoch,
        on_change,
        clock=time.time,
    ):
        if (
            type(namespace) is not str
            or not _NAMESPACE.fullmatch(namespace)
            or not all(
                callable(item)
                for item in (validate_credentials, materialize, current_epoch, on_change, clock)
            )
        ):
            raise ProviderError("read-grant-manager-invalid")
        self.namespace = namespace
        self._validate_credentials, self._materialize = validate_credentials, materialize
        self._current_epoch, self._on_change, self._clock = current_epoch, on_change, clock
        directory = Path(directory)
        if directory.is_symlink():
            raise ProviderError("unsafe-token-directory")
        try:
            self._fernet = Fernet(key.encode("ascii") if isinstance(key, str) else key)
        except (TypeError, ValueError, UnicodeError):
            raise ProviderError("invalid-secret-key") from None
        try:
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            if os.name != "nt":
                directory.chmod(0o700)
            self.path = directory / (namespace + ".sqlite3")
            if self.path.is_symlink():
                raise ProviderError("unsafe-token-file")
            with self._db() as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS grant_namespace(id INTEGER PRIMARY KEY CHECK(id=1), namespace TEXT NOT NULL)"
                )
                db.execute("INSERT OR IGNORE INTO grant_namespace VALUES(1,?)", (namespace,))
                if db.execute("SELECT namespace FROM grant_namespace WHERE id=1").fetchone() != (namespace,):
                    raise ProviderError("read-grant-namespace-mismatch")
                db.execute("""CREATE TABLE IF NOT EXISTS read_grants (
                    account TEXT PRIMARY KEY, revision INTEGER NOT NULL CHECK(revision>0), epoch INTEGER NOT NULL CHECK(epoch>=0),
                    state TEXT NOT NULL CHECK(state IN ('pending-connect','connected','pending-revoke','revoked')),
                    payload BLOB, CHECK((state IN ('pending-connect','connected') AND payload IS NOT NULL)
                        OR (state IN ('pending-revoke','revoked') AND payload IS NULL)))""")
            if os.name != "nt":
                self.path.chmod(0o600)
        except OSError:
            raise ProviderError("read-grant-store-unavailable") from None

    @contextmanager
    def _db(self):
        db = None
        try:
            db = sqlite3.connect(self.path, timeout=5)
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA secure_delete=ON")
            with db:
                yield db
        except sqlite3.Error:
            raise ProviderError("read-grant-store-unavailable") from None
        finally:
            if db is not None:
                db.close()

    def _epoch(self, account):
        try:
            epoch = self._current_epoch(account)
        except Exception:
            return None
        return epoch if _counter(epoch) else None

    def _now(self):
        try:
            now = self._clock()
        except Exception:
            raise ProviderError("read-grant-clock-unavailable") from None
        if type(now) not in (int, float) or not math.isfinite(now):
            raise ProviderError("read-grant-clock-unavailable")
        return now

    def _canonical_credentials(self, value):
        try:
            # The JSON round-trip detaches the caller's dict and rejects exotic
            # objects before the provider validator can retain them.
            if type(value) is not dict or len(_json(value)) > _MAX_PLAINTEXT:
                raise ValueError()
            normalized = self._validate_credentials(json.loads(_json(value)))
            if (
                type(normalized) is not dict
                or not {"scopes", "expires_at"} <= normalized.keys()
                or len(_json(normalized)) > _MAX_PLAINTEXT
            ):
                raise ValueError()
            scopes, expiry = normalized.get("scopes"), normalized.get("expires_at")
            if (
                type(scopes) is not list
                or not 1 <= len(scopes) <= 16
                or any(
                    type(scope) is not str
                    or not 1 <= len(scope) <= 512
                    or not scope.isascii()
                    or any(not 33 <= ord(char) <= 126 for char in scope)
                    for scope in scopes
                )
                or len(scopes) != len(set(scopes))
                or expiry is not None
                and (type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= 0)
            ):
                raise ValueError()
            return json.loads(_json(normalized))
        except Exception:
            # Provider validators may see credentials; never reveal their raw errors.
            raise ProviderError("read-grant-credential-invalid") from None

    def _encode(self, account, revision, epoch, credentials):
        raw = _json(
            {
                "namespace": self.namespace,
                "account_id": account,
                "revision": revision,
                "epoch": epoch,
                "credentials": credentials,
            }
        )
        if len(raw) > _MAX_PLAINTEXT:
            raise ProviderError("read-grant-credential-invalid")
        return self._fernet.encrypt(raw)

    def _decode(self, account, row):
        revision, epoch, state, payload = row
        try:
            if (
                state not in {"connected", "pending-connect"}
                or type(payload) is not bytes
                or len(payload) > _MAX_CIPHERTEXT
            ):
                raise ValueError()
            raw = self._fernet.decrypt(payload)
            if len(raw) > _MAX_PLAINTEXT:
                raise ValueError()
            record = json.loads(raw, object_pairs_hook=_unique, parse_constant=_nonfinite)
            if (
                type(record) is not dict
                or set(record) != {"namespace", "account_id", "revision", "epoch", "credentials"}
                or record["namespace"] != self.namespace
                or record["account_id"] != account
                or not _counter(record["revision"], 1)
                or record["revision"] != revision
                or not _counter(record["epoch"])
                or record["epoch"] != epoch
            ):
                raise ValueError()
            credentials = self._canonical_credentials(record["credentials"])
            if _json(credentials) != _json(record["credentials"]):
                raise ValueError()
            return credentials
        except (
            InvalidToken,
            ProviderError,
            ValueError,
            TypeError,
            UnicodeError,
            RecursionError,
            OverflowError,
        ):
            raise ProviderError("read-grant-store-locked") from None

    def _row(self, account, db=None):
        if db is None:
            with self._db() as db:
                return self._row(account, db)
        return db.execute(
            "SELECT revision,epoch,state,payload FROM read_grants WHERE account=?", (account,)
        ).fetchone()

    def revision(self, account_id):
        row = self._row(_account(account_id))
        return row[0] if row else 0

    def _stage(self, account, expected_revision, expected_epoch, state, payload):
        if (
            not _counter(expected_revision)
            or expected_revision == _MAX_COUNTER
            or not _counter(expected_epoch)
            or self._epoch(account) != expected_epoch
        ):
            raise ProviderError("read-grant-owner-epoch-changed")
        revision = expected_revision + 1
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(account, db)
            if (row[0] if row else 0) != expected_revision:
                raise ProviderError("read-grant-connection-changed")
            if row and row[2].startswith("pending-") and state == "pending-connect":
                raise ProviderError("read-grant-publication-pending")
            db.execute(
                "INSERT OR REPLACE INTO read_grants VALUES(?,?,?,?,?)",
                (account, revision, expected_epoch, state, payload),
            )
        return revision

    def publish(self, account_id, *, expected_revision, expected_epoch, credentials):
        """Stage an explicitly verified host grant; no discovery or OAuth here."""
        account = _account(account_id)
        if (
            not _counter(expected_revision)
            or expected_revision == _MAX_COUNTER
            or not _counter(expected_epoch)
        ):
            raise ProviderError("read-grant-connection-changed")
        canonical = self._canonical_credentials(credentials)
        if canonical["expires_at"] is not None and canonical["expires_at"] <= self._now():
            raise ProviderError("read-grant-expired")
        payload = self._encode(account, expected_revision + 1, expected_epoch, canonical)
        return self._finish(
            account, self._stage(account, expected_revision, expected_epoch, "pending-connect", payload)
        )

    def revoke(self, account_id, *, expected_revision, expected_epoch):
        """Local tombstone; removes payload without decrypting it or contacting provider."""
        account = _account(account_id)
        return self._finish(
            account, self._stage(account, expected_revision, expected_epoch, "pending-revoke", None)
        )

    def recover(self, account_id):
        account = _account(account_id)
        row = self._row(account)
        if row is None:
            return 0
        return self._finish(account, row[0]) if row[2].startswith("pending-") else row[0]

    def _finish(self, account, revision):
        row = self._row(account)
        if row is None or row[0] != revision:
            raise ProviderError("read-grant-connection-changed")
        if row[2] in {"connected", "revoked"}:
            return revision
        prior_epoch, state = row[1], row[2]
        event = "connected" if state == "pending-connect" else "revoked"
        credentials = self._decode(account, row) if event == "connected" else None
        try:
            epoch = self._on_change(self.namespace, account, prior_epoch, revision, event)
        except Exception:
            raise ProviderError("read-grant-publication-pending") from None
        if not _counter(epoch) or epoch <= prior_epoch or self._epoch(account) != epoch:
            raise ProviderError("read-grant-publication-pending")
        payload = self._encode(account, revision, epoch, credentials) if credentials is not None else None
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            held = self._row(account, db)
            if held and held[0] == revision and held[1] == epoch and held[2] == event:
                return revision
            if held != row:
                raise ProviderError("read-grant-connection-changed")
            db.execute(
                "UPDATE read_grants SET epoch=?,state=?,payload=? WHERE account=? AND revision=?",
                (epoch, event, payload, account, revision),
            )
        return revision

    def _current(self, account):
        row = self._row(account)
        if row is None:
            return None, {
                "namespace": self.namespace,
                "connected": False,
                "reason": "not-connected",
                "revision": 0,
                "epoch": self._epoch(account),
            }
        revision, epoch, state, _ = row
        status = {
            "namespace": self.namespace,
            "connected": False,
            "reason": state,
            "revision": revision,
            "epoch": epoch,
        }
        if state != "connected":
            return None, status
        if self._epoch(account) != epoch:
            return None, status | {"reason": "owner-epoch-changed"}
        credentials = self._decode(account, row)
        expiry = credentials["expires_at"]
        if expiry is not None and expiry <= self._now():
            return None, status | {"reason": "expired"}
        try:
            grant = self._materialize(account, revision, epoch, credentials)
        except Exception:
            raise ProviderError("read-grant-store-locked") from None
        if grant is None:
            raise ProviderError("read-grant-store-locked")
        if self._row(account) != row or self._epoch(account) != epoch:
            return None, status | {"reason": "connection-changed"}
        if expiry is not None and expiry <= self._now():
            return None, status | {"reason": "expired"}
        return grant, status | {
            "connected": True,
            "reason": "connected",
            "scopes": list(credentials["scopes"]),
            "expires_at": expiry,
        }

    def load(self, account_id):
        return self._current(_account(account_id))[0]

    def status(self, account_id):
        """No secret, subject, arbitrary provider fields or raw errors in status."""
        try:
            return self._current(_account(account_id))[1]
        except ProviderError as error:
            return {
                "namespace": self.namespace,
                "connected": False,
                "reason": error.code,
                "revision": None,
                "epoch": None,
            }
