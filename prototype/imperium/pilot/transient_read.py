"""One-use, session-local presentation for explicitly transient provider reads.

This is not a provider, cache, worker queue or a new authority path. A closed
adapter must validate its full evidence and project a display-only JSON object.
The existing exact review worker must commit the *generic* audit receipt first.
Only that same live local session can publish and consume one projection.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import math
import re
import sqlite3
import threading
import time

from .contracts import ProviderError
from .read_providers import BY_OPERATION
from .store import Store


AUDIT_FIELDS = frozenset({"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"})
MAX_BYTES = 64 * 1024
MAX_LIFETIME = 60.0
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)\Z", re.ASCII)
_OPAQUE = re.compile(r"[a-f0-9]{32}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")


def audit_receipt_matches(receipt, provider, operation):
    """Validate an audit-only schema, not reusable provider Evidence.

    Callers must separately prove full adapter evidence and the exact current
    host grant/task binding. A valid shape by itself grants no authority.
    """
    if (
        type(receipt) is not dict
        or set(receipt) != AUDIT_FIELDS
        or receipt["provider"] != provider
        or receipt["operation"] != operation
        or receipt["verified"] is not True
        or receipt["provider_metadata_persisted"] is not False
        or type(receipt["retrieved_at"]) is not str
        or not _TIMESTAMP.fullmatch(receipt["retrieved_at"])
    ):
        return False
    try:
        return datetime.fromisoformat(receipt["retrieved_at"]).utcoffset() == timedelta(0)
    except (ValueError, OverflowError):
        return False


@dataclass(frozen=True, repr=False)
class ReadBinding:
    account: str
    epoch: int
    session_id: str
    scope: int
    generation: int
    event_id: str
    action_id: str
    action_digest: str
    namespace: str
    revision: int
    admission_epoch: int
    provider: str
    operation: str

    @classmethod
    def from_task(cls, session, task, scope, namespace, provider):
        if type(task) is not dict:
            return None
        args = task["args"]
        marker = args.get("local_review")
        connection = Store.external_read_binding(args)
        spec = BY_OPERATION.get(args.get("name"))
        if (
            type(marker) is not dict
            or marker
            != {"session_id": session.id, "generation": session.generation, "event_id": session.event_id}
            or task["account_id"] != session.account_id
            or task["epoch"] != session.epoch
            or type(task["id"]) is not str
            or not _OPAQUE.fullmatch(task["id"])
            or type(task["action_digest"]) is not str
            or not _DIGEST.fullmatch(task["action_digest"])
            or connection is None
            or connection[0] != namespace
            or type(connection[1]) is not int
            or type(args.get("read_admission_epoch")) is not int
            or type(args.get("name")) is not str
            or spec is None
            or spec.namespace != namespace
            or spec.provider != provider
        ):
            return None
        return cls(
            session.account_id,
            session.epoch,
            session.id,
            scope,
            session.generation,
            session.event_id,
            task["id"],
            task["action_digest"],
            namespace,
            connection[1],
            args["read_admission_epoch"],
            provider,
            args["name"],
        )


def _normal(session, db):
    if (
        getattr(session, "local_review_enabled", False) is not True
        or getattr(session, "owner_offline", False)
        or session.crew_profile
        or session._carrier_live is not None
        or session.closed
        or session.busy
        or session.listening_context is not None
        or session._active_session(db) is None
        or session.event_id is None
    ):
        return None
    row = db.execute(
        "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (session.account_id,)
    ).fetchone()
    if row and (row["enabled"] or row["muted"]):
        return None
    return row["generation"] if row else 0


def _bound_task(session, action_id, namespace, provider, *, states):
    """Reuse the actual current local-review/grant/approval gates, not a new one."""
    from . import local_review

    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            scope = _normal(session, db)
            if scope is None:
                return None
            task = local_review._row(session, db, action_id, require_turn=True)
            if (
                task is None
                or task["state"] not in states
                or not local_review.dispatch_approved(db, task, session.store.clock())
            ):
                return None
            binding = ReadBinding.from_task(session, task, scope, namespace, provider)
            return (binding, task) if binding is not None else None
    except (ProviderError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, OSError):
        return None


def capture(session, action_id, namespace, provider):
    """Create a bounded slot only for the already approved exact current turn.

    The host chooses namespace/provider from its explicit transient-only policy,
    not the user/model and not a connector response. It must hold this slot in
    the one approval worker closure, never register it process-wide.
    """
    if type(action_id) is not str or not _OPAQUE.fullmatch(action_id):
        return None
    row = _bound_task(session, action_id, namespace, provider, states={"waiting", "running"})
    return TransientReadSlot(session, row[0]) if row else None


def _projection_bytes(value):
    """Validate structural bounds of an adapter's *closed display projection*.

    This is deliberately not provider schema validation. The registered
    adapter must select its permitted fields, omit source IDs/proofs and reject
    invalid evidence before calling the slot. No Evidence object or full
    Evidence-shaped dict may be substituted for that display contract.
    """
    if (
        type(value) is not dict
        or value.get("metadata_retention") != "transient-only"
        or AUDIT_FIELDS <= set(value)
        or {"provider", "operation", "external_id", "retrieved_at", "data", "verified"} <= set(value)
    ):
        return None
    budget = 4096

    def valid(item, depth=0):
        nonlocal budget
        budget -= 1
        if depth > 12 or budget < 0:
            return False
        if type(item) is dict:
            return len(item) <= 64 and all(
                type(key) is str and 0 < len(key) <= 80 and valid(child, depth + 1)
                for key, child in item.items()
            )
        if type(item) is list:
            return len(item) <= 64 and all(valid(child, depth + 1) for child in item)
        if type(item) is str:
            return len(item) <= 4096
        return (
            item is None
            or type(item) is bool
            or (type(item) is int and abs(item) <= 2**53 - 1)
            or (type(item) is float and math.isfinite(item))
        )

    if not valid(value):
        return None
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf8")
    except (ValueError, TypeError, UnicodeError, OverflowError):
        return None
    return encoded if len(encoded) <= MAX_BYTES else None


class TransientReadSlot:
    """One session, one exact reviewed task, one ephemeral display frame.

    Close/drop on lifecycle changes. The daemon timer independently drops an
    unconsumed payload by the fixed deadline, even without another browser
    message. A taken frame is an immediate send-only object; callers must not
    retain it in a task, conversation, trace, retry, or activity structure.
    """

    def __init__(self, session, binding, *, lifetime=MAX_LIFETIME):
        if type(lifetime) not in (int, float) or not 0 < lifetime <= MAX_LIFETIME:
            raise ValueError("transient-lifetime-invalid")
        self._session = session
        self.binding = binding
        self._expires = time.monotonic() + lifetime
        self._lock = threading.Lock()
        self._closed = False
        self._payload = None
        self._audit = None
        self._taken_audit = None
        self._timer = threading.Timer(lifetime, self.close)
        self._timer.daemon = True
        self._timer.start()

    def __repr__(self):
        return "<TransientReadSlot>"

    def close(self):
        with self._lock:
            self._closed = True
            self._payload = self._audit = self._taken_audit = None
            self._timer.cancel()

    def _live(self):
        with self._lock:
            return not self._closed and time.monotonic() < self._expires

    def _current(self, *, states, audit=None):
        binding = self.binding
        result = _bound_task(
            self._session, binding.action_id, binding.namespace, binding.provider, states=states
        )
        return bool(
            result
            and result[0] == binding
            and (
                "verified" not in states
                or audit_receipt_matches(result[1]["result"], binding.provider, binding.operation)
            )
            and (
                audit is None
                or (
                    audit_receipt_matches(audit, binding.provider, binding.operation)
                    and result[1]["result"] == audit
                )
            )
        )

    def dispatch_allowed(self, task):
        """Admission/recheck for the exact claimed task; no permission expansion."""
        try:
            candidate = ReadBinding.from_task(
                self._session, task, self.binding.scope, self.binding.namespace, self.binding.provider
            )
            return bool(
                self._live()
                and candidate == self.binding
                and task["state"] == "running"
                and self._current(states={"running"})
                and self._live()
            )
        except (KeyError, TypeError, AttributeError):
            return False

    def publish(self, projection, audit):
        """Offer once, only *after* the exact durable generic audit has committed."""
        encoded = _projection_bytes(projection)
        if (
            encoded is None
            or not self._live()
            or not audit_receipt_matches(audit, self.binding.provider, self.binding.operation)
            or not self._current(states={"verified"}, audit=audit)
        ):
            self.close()
            return False
        with self._lock:
            if self._closed or time.monotonic() >= self._expires or self._payload is not None:
                return False
            self._payload = encoded
            # The generic audit is detached and has no literal provider data.
            self._audit = dict(audit)
            return True

    def consume(self):
        """Retire before returning; one immediate display, never replay/recover."""
        with self._lock:
            if self._closed:
                return None
            encoded, audit = self._payload, self._audit
            valid = time.monotonic() < self._expires
            self._closed = True
            self._payload = self._audit = None
            self._taken_audit = audit if valid else None
        if (
            not valid
            or encoded is None
            or audit is None
            or not self._current(states={"verified"}, audit=audit)
        ):
            self.close()
            return None
        remaining = min(int(MAX_LIFETIME * 1000), int((self._expires - time.monotonic()) * 1000))
        with self._lock:
            current = self._taken_audit is audit
        if remaining <= 0 or not current:
            self.close()
            return None
        binding = self.binding
        return {
            "type": "studio-transient-read",
            "scope": binding.scope,
            "generation": binding.generation,
            "action_id": binding.action_id,
            "digest": binding.action_digest,
            "operation": binding.operation,
            "ttl_ms": remaining,
            "projection": json.loads(encoded),
        }

    def presentation_current(self):
        """Final immediate send gate after consume, under the caller's session lock.

        The browser must independently match the active review, scope and
        generation. This is not a request to retain or repeat the projection.
        """
        with self._lock:
            audit = self._taken_audit
        if audit is None or not self._current(states={"verified"}, audit=audit):
            return False
        with self._lock:
            return self._taken_audit is audit and time.monotonic() < self._expires
