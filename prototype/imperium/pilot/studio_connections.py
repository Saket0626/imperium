"""Exact local owner removal of an independently admitted read connection.

This is a local protected-grant tombstone, not a provider account/API revocation.
The model and returned source content have no access to these controls.
"""

from hashlib import sha256
import hmac
import re
import sqlite3

from .contracts import ProviderError
from .read_providers import BY_NAMESPACE
from .store import encode


_DIGEST = re.compile(r"[a-f0-9]{64}\Z")


def _current(session, namespace, scope):
    if (
        type(namespace) is not str
        or namespace not in BY_NAMESPACE
        or type(scope) is not int
        or scope < 0
        or session.crew_profile
        or getattr(session, "owner_offline", False)
        or getattr(session, "_carrier_live", None) is not None
    ):
        return None
    spec = BY_NAMESPACE[namespace]
    manager = getattr(session.pilot, spec.runtime + "_manager", None)
    if manager is None:
        return None
    with session.store.read_db(timeout=0.05) as db:
        if session._active_session(db) is None:
            return None
        state = db.execute(
            "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (session.account_id,)
        ).fetchone()
        if (state["generation"] if state else 0) != scope or (state and (state["enabled"] or state["muted"])):
            return None
        status = manager.status(session.account_id)
        revision, admission = status.get("revision"), status.get("epoch")
        if (
            status.get("connected") is not True
            or type(revision) is not int
            or revision <= 0
            or type(admission) is not int
            or admission < 0
            or not session.store.read_connection_current(
                namespace, session.account_id, revision, admission, _db=db
            )
        ):
            return None
        digest = sha256(
            encode(
                [
                    session.id,
                    session.account_id,
                    session.epoch,
                    session.generation,
                    scope,
                    namespace,
                    revision,
                    admission,
                ]
            ).encode()
        ).hexdigest()
        return manager, {
            "namespace": namespace,
            "label": spec.label,
            "scope": scope,
            "revision": revision,
            "admission": admission,
            "digest": digest,
        }


def prepare(session, namespace, scope):
    """Display-only exact saved connection preview; no mutation or HTTP."""
    try:
        record = _current(session, namespace, scope)
        return record[1] if record else None
    except (ProviderError, OSError, sqlite3.Error, AttributeError, ValueError, TypeError):
        return None


def confirm(session, namespace, scope, digest):
    """Retire only the reviewed grant; report success only after both proofs."""
    if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
        return "unavailable"
    try:
        with session.lock:
            if session.busy or session.listening_context is not None:
                return "unavailable"
            record = _current(session, namespace, scope)
            if record is None:
                return "unavailable"
            manager, exact = record
            if not hmac.compare_digest(digest, exact["digest"]):
                return "changed"
            account = session.account_id
            # Provider-specific CAS and the shared callback protect against a
            # publication/route race after the explicit local session check.
            try:
                new_revision = manager.revoke(
                    account, expected_revision=exact["revision"], expected_epoch=exact["admission"]
                )
            except (ProviderError, OSError, sqlite3.Error, ValueError):
                return "uncertain"
            status = manager.status(account)
            with session.store.read_db(timeout=0.05) as db:
                mirror = session.store._read_connection(db, namespace, account)
                confirmed = (
                    type(new_revision) is int
                    and new_revision == exact["revision"] + 1
                    and status.get("connected") is False
                    and status.get("reason") == "revoked"
                    and status.get("revision") == new_revision
                    and status.get("epoch") == exact["admission"] + 1
                    and mirror is not None
                    and mirror["event"] == "revoked"
                    and mirror["revision"] == new_revision
                    and mirror["epoch"] == status["epoch"]
                )
            return "removed-local" if confirmed else "uncertain"
    except (ProviderError, OSError, sqlite3.Error, AttributeError, ValueError, TypeError):
        return "uncertain"
