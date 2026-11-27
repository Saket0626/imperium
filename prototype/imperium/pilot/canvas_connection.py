"""Protected, account/epoch-bound local Canvas grant publication.

Only a trusted host that has already verified the Canvas principal and consent
may call ``publish``. The API does not discover credentials, authorize a user,
contact Canvas, refresh OAuth, or grant VANCE permissions. A connection change
is staged durably before the shared-store fence, and pending grants cannot load.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import sqlite3
import time
from typing import Callable

from cryptography.fernet import Fernet, InvalidToken

from ..canvas_read import _TOKEN
from .canvas_provider import (
    _ACCOUNT,
    _canonical_id,
    _safe_origin,
    ASSIGNMENTS_SCOPE,
    COURSES_SCOPE,
    CanvasGrant,
)
from .contracts import ProviderError


_SCOPES = frozenset({COURSES_SCOPE, ASSIGNMENTS_SCOPE})
_MAX_REVISION = (2**63) - 1


def _counter(value, *, minimum=0):
    return type(value) is int and minimum <= value <= _MAX_REVISION


def _account(value):
    if type(value) is not str or not _ACCOUNT.fullmatch(value):
        raise ProviderError("canvas-account-invalid")
    return value


def _record(account_id, revision, epoch, origin, canvas_user_id, scopes, access_token, expires_at):
    """Closed credential-only record; no arbitrary provider response storage."""
    account_id = _account(account_id)
    if not _counter(revision, minimum=1) or not _counter(epoch):
        raise ProviderError("canvas-grant-invalid")
    origin, canvas_user_id = _safe_origin(origin), _canonical_id(canvas_user_id)
    if type(scopes) not in (list, tuple, frozenset) or not all(type(scope) is str for scope in scopes):
        raise ProviderError("canvas-scope-invalid")
    unique = frozenset(scopes)
    if len(unique) != len(scopes) or COURSES_SCOPE not in unique or not unique.issubset(_SCOPES):
        raise ProviderError("canvas-scope-invalid")
    if (
        type(access_token) is not str
        or not 1 <= len(access_token) <= 4096
        or not _TOKEN.fullmatch(access_token)
    ):
        raise ProviderError("canvas-credential-invalid")
    if expires_at is not None and (
        type(expires_at) not in (int, float) or not math.isfinite(expires_at) or expires_at <= 0
    ):
        raise ProviderError("canvas-grant-expiry-invalid")
    return {
        "account_id": account_id,
        "revision": revision,
        "epoch": epoch,
        "origin": origin,
        "canvas_user_id": canvas_user_id,
        "scopes": sorted(unique),
        "access_token": access_token,
        "expires_at": expires_at,
    }


class CanvasConnectionStore:
    """Encrypted grants and durable revocation tombstones, with a shared fence.

    ``current_epoch(account_id)`` reads authoritative owner eligibility and the
    Canvas admission epoch, which is distinct from the global task epoch.
    ``on_change(account_id, expected_epoch, revision, event)`` atomically retires
    old derived state in the shared store and returns the new Canvas admission.
    It MUST be replay-safe/idempotent by account/revision/event, reject a stale
    or superseded event, and return None when it cannot apply. A new connection
    must never be inferred from model output or an unverified provider payload.

    The callback runs outside the credential transaction: a crash leaves an
    unavailable pending connection recoverable by ``recover``. A concurrent
    revoke may supersede a pending publication; no stale finisher can enable it.
    A connection change is locally irreversible once its revision advances.
    """

    def __init__(
        self,
        directory,
        key,
        *,
        current_epoch: Callable[[str], int | None],
        on_change: Callable[[str, int, int, str], int | None],
        clock=time.time,
    ):
        if not callable(current_epoch) or not callable(on_change) or not callable(clock):
            raise ProviderError("canvas-connection-manager-invalid")
        self._current_epoch = current_epoch
        self._on_change = on_change
        self._clock = clock
        directory = Path(directory)
        if directory.is_symlink():
            raise ProviderError("unsafe-token-directory")
        try:
            self._fernet = Fernet(key.encode("ascii") if isinstance(key, str) else key)
        except (ValueError, TypeError, UnicodeError):
            raise ProviderError("invalid-secret-key") from None
        try:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            if os.name != "nt":
                directory.chmod(0o700)
            self.path = directory / "canvas.sqlite"
            if self.path.is_symlink():
                raise ProviderError("unsafe-token-file")
            with self._db() as db:
                db.execute("""CREATE TABLE IF NOT EXISTS connections (
                    account TEXT PRIMARY KEY, revision INTEGER NOT NULL, epoch INTEGER NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('pending-connect','connected','pending-revoke','revoked')),
                    payload BLOB,
                    CHECK((state IN ('pending-connect','connected') AND payload IS NOT NULL)
                          OR (state IN ('pending-revoke','revoked') AND payload IS NULL)))""")
            if os.name != "nt":
                self.path.chmod(0o600)
        except OSError:
            raise ProviderError("canvas-grant-store-unavailable") from None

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
            raise ProviderError("canvas-grant-store-unavailable") from None
        finally:
            if db is not None:
                db.close()

    def _encode(self, record):
        return self._fernet.encrypt(json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8"))

    def _decode(self, account_id, row):
        revision, epoch, state, payload = row
        try:
            if (
                state not in ("connected", "pending-connect")
                or type(payload) is not bytes
                or len(payload) > 16384
            ):
                raise ValueError()
            record = json.loads(self._fernet.decrypt(payload))
            if type(record) is not dict or set(record) != {
                "account_id",
                "revision",
                "epoch",
                "origin",
                "canvas_user_id",
                "scopes",
                "access_token",
                "expires_at",
            }:
                raise ValueError()
            if (record["account_id"], record["revision"], record["epoch"]) != (account_id, revision, epoch):
                raise ValueError()
            return _record(**record)
        except (InvalidToken, ProviderError, ValueError, TypeError, UnicodeError, OverflowError):
            raise ProviderError("canvas-grant-store-locked") from None

    def _epoch(self, account_id):
        try:
            result = self._current_epoch(account_id)
        except Exception:
            return None
        return result if _counter(result) else None

    def _row(self, account_id, *, db=None):
        if db is None:
            with self._db() as current:
                return self._row(account_id, db=current)
        return db.execute(
            "SELECT revision,epoch,state,payload FROM connections WHERE account=?", (account_id,)
        ).fetchone()

    def revision(self, account_id):
        row = self._row(_account(account_id))
        return row[0] if row else 0

    def _start(self, account_id, expected_revision, expected_epoch, state, payload):
        account_id = _account(account_id)
        if (
            not _counter(expected_revision)
            or expected_revision == _MAX_REVISION
            or not _counter(expected_epoch)
            or self._epoch(account_id) != expected_epoch
        ):
            raise ProviderError("canvas-owner-epoch-changed")
        revision = expected_revision + 1
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(account_id, db=db)
            if (row[0] if row else 0) != expected_revision:
                raise ProviderError("canvas-connection-changed")
            if row is not None and row[2].startswith("pending-") and state == "pending-connect":
                raise ProviderError("canvas-connection-publication-pending")
            # Revoke may supersede a pending grant; payload is removed now,
            # regardless of whether the shared-store callback later succeeds.
            db.execute(
                "INSERT OR REPLACE INTO connections VALUES(?,?,?,?,?)",
                (account_id, revision, expected_epoch, state, payload),
            )
        return revision

    def publish(
        self,
        account_id,
        *,
        expected_revision,
        expected_epoch,
        origin,
        canvas_user_id,
        scopes,
        access_token,
        expires_at=None,
    ):
        """Compare-and-stage an explicitly verified grant; no live OAuth authority."""
        if not _counter(expected_revision) or expected_revision == _MAX_REVISION:
            raise ProviderError("canvas-connection-changed")
        record = _record(
            account_id,
            expected_revision + 1,
            expected_epoch,
            origin,
            canvas_user_id,
            scopes,
            access_token,
            expires_at,
        )
        if expires_at is not None and expires_at <= self._clock():
            raise ProviderError("canvas-reconnect-required")
        revision = self._start(
            account_id, expected_revision, expected_epoch, "pending-connect", self._encode(record)
        )
        return self._finish(account_id, revision)

    def revoke(self, account_id, *, expected_revision, expected_epoch):
        """Compare-and-tombstone without decrypting the old connection."""
        revision = self._start(account_id, expected_revision, expected_epoch, "pending-revoke", None)
        return self._finish(account_id, revision)

    def recover(self, account_id):
        """Replay only the currently staged revision, never invent a new grant."""
        account_id = _account(account_id)
        row = self._row(account_id)
        if row is None:
            return 0
        if not row[2].startswith("pending-"):
            return row[0]
        return self._finish(account_id, row[0])

    def _finish(self, account_id, revision):
        row = self._row(account_id)
        if row is None or row[0] != revision:
            raise ProviderError("canvas-connection-changed")
        if row[2] in ("connected", "revoked"):
            # Concurrent recovery of the same exact revision may already have
            # finished. This is not an assertion of current eligibility.
            return revision
        previous_epoch, state = row[1], row[2]
        event = "connected" if state == "pending-connect" else "revoked"
        # Corrupt/locked credentials cannot publish as an active connection.
        record = self._decode(account_id, row) if event == "connected" else None
        try:
            published_epoch = self._on_change(account_id, previous_epoch, revision, event)
        except Exception:
            raise ProviderError("canvas-connection-publication-pending") from None
        if (
            not _counter(published_epoch)
            or published_epoch <= previous_epoch
            or self._epoch(account_id) != published_epoch
        ):
            raise ProviderError("canvas-connection-publication-pending")
        payload = self._encode({**record, "epoch": published_epoch}) if record is not None else None
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            held = self._row(account_id, db=db)
            if held is None or held[0] != revision:
                raise ProviderError("canvas-connection-changed")
            if held[2] == event and held[1] == published_epoch:
                return revision  # Identical idempotent recovery already completed.
            if held != row:
                raise ProviderError("canvas-connection-changed")
            db.execute(
                "UPDATE connections SET epoch=?,state=?,payload=? WHERE account=? AND revision=?",
                (published_epoch, event, payload, account_id, revision),
            )
        return revision

    def _current(self, account_id):
        account_id = _account(account_id)
        row = self._row(account_id)
        if row is None:
            return None, {
                "connected": False,
                "reason": "not-connected",
                "revision": 0,
                "epoch": self._epoch(account_id),
            }
        revision, epoch, state, _ = row
        status = {"connected": False, "reason": state, "revision": revision, "epoch": epoch}
        if state != "connected":
            return None, status
        if self._epoch(account_id) != epoch:
            return None, {**status, "reason": "owner-epoch-changed"}
        record = self._decode(account_id, row)
        if record["expires_at"] is not None and record["expires_at"] <= self._clock():
            return None, {**status, "reason": "expired"}
        if self._row(account_id) != row or self._epoch(account_id) != epoch:
            return None, {**status, "reason": "connection-changed"}
        grant = CanvasGrant(
            account_id,
            record["origin"],
            record["canvas_user_id"],
            revision,
            frozenset(record["scopes"]),
            record["access_token"],
            record["expires_at"],
            epoch,
        )
        return grant, {
            **status,
            "connected": True,
            "reason": "connected",
            "origin": grant.origin,
            "canvas_user_id": grant.canvas_user_id,
            "scopes": sorted(grant.scopes),
            "expires_at": grant.expires_at,
        }

    def load(self, account_id):
        """Return an exact current grant for trusted runtime use, not public metadata."""
        return self._current(account_id)[0]

    def status(self, account_id):
        """Connection metadata contains no credential, raw provider content or key."""
        try:
            return self._current(account_id)[1]
        except ProviderError as error:
            return {"connected": False, "reason": error.code, "revision": None, "epoch": None}
