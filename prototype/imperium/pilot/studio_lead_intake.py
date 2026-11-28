"""One explicitly reviewed local owner lead intake, never an outgoing action.

The short-lived slot belongs to one authenticated Studio transport. The owner
inputs are not a model prompt, provider data, a recipient binding or a grant.
Only the existing lead journal records them, after the exact preview is confirmed.
"""

from __future__ import annotations

from hashlib import sha256
import hmac
import json
import math
import re
import secrets
import sqlite3

from .contracts import ProviderError
from .leads import _config, _normalize_fields
from .privacy import _table, blocked
from .store import encode, identity
from .studio_lead_queue import MAX_WORKFLOWS, _current, _workflow

VERSION = "studio-lead-intake-v1"
PROOF_LIFETIME = 120
_WORKFLOW = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_FIELDS = {"name", "email", "need"}
_INVALID = (ProviderError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, OSError)


def _binding(session, scope, generation, db):
    return (
        type(scope) is int
        and scope >= 0
        and type(generation) is int
        and generation >= 0
        and session.local_review_enabled is True
        and session.generation == generation
        and not session.busy
        and session.listening_context is None
        and _current(session, scope, db)
    )


def _selected(session, db, workflow_id, revision):
    if not _table(db, "lead_workflows"):
        return None
    # The exact same visible workflow boundary as the local queue. A guessed
    # identifier outside its bounded first page cannot obtain a review slot.
    rows = db.execute(
        "SELECT id,revision,config FROM lead_workflows WHERE account_id=? ORDER BY id LIMIT ?",
        (session.account_id, MAX_WORKFLOWS),
    ).fetchall()
    for row in rows:
        if row["id"] != workflow_id or row["revision"] != revision:
            continue
        entry = _workflow(row, session.store.clock())
        if entry and entry["owner_intake_enabled"]:
            return _config(json.loads(row["config"]))
    return None


def _inputs(fields):
    if type(fields) is not dict or not fields or set(fields) - _FIELDS:
        raise ProviderError("invalid-lead-fields")
    values = _normalize_fields(fields)
    # SQLite/JSON/digest must all accept the same literal UTF-8 text.
    encode(values).encode("utf-8")
    return values


def _digest(session, payload):
    return sha256(
        encode([VERSION, session.id, session.account_id, session.epoch, payload]).encode()
    ).hexdigest()


class IntakePreview:
    """Single-use exact proposal; not serializable as a durable task or receipt."""

    def __init__(self, session, payload):
        self._session = session
        self._payload = payload
        self._digest = _digest(session, payload)

    def retire(self):
        with self._session.lock:
            self._payload = None

    def preview(self):
        session = self._session
        try:
            with session.lock, session.store.read_db(timeout=0.05) as db:
                payload = self._payload
                if (
                    payload is None
                    or session.store.clock() >= payload["expires_at"]
                    or not _binding(session, payload["scope"], payload["generation"], db)
                    or not self._config_current(db, payload)
                ):
                    self.retire()
                    return None
                return {
                    "version": VERSION,
                    "scope": payload["scope"],
                    "generation": payload["generation"],
                    "workflow_id": payload["workflow_id"],
                    "revision": payload["revision"],
                    "fields": dict(payload["fields"]),
                    "expires_at": payload["expires_at"],
                    "digest": self._digest,
                }
        except _INVALID:
            self.retire()
            return None

    def _config_current(self, db, payload):
        config = _selected(self._session, db, payload["workflow_id"], payload["revision"])
        return (
            config
            if config and sha256(encode(config).encode()).hexdigest() == payload["config_digest"]
            else None
        )

    def confirm(self, session, scope, generation, digest):
        # Consume even if the confirmation is stale, malformed, or fails. No
        # automatic retry after an uncertain commit. Queue inspection is separate.
        with self._session.lock:
            payload = self._payload
            self.retire()
            if (
                session is not self._session
                or payload is None
                or type(digest) is not str
                or not _DIGEST.fullmatch(digest)
                or not hmac.compare_digest(self._digest, digest)
                or type(scope) is not int
                or type(generation) is not int
                or payload["scope"] != scope
                or payload["generation"] != generation
                or session.store.clock() >= payload["expires_at"]
            ):
                return {"status": "changed"}
            try:
                with session.store.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if not _binding(session, scope, generation, db):
                        return {"status": "changed"}
                    config = self._config_current(db, payload)
                    if config is None or session.store.clock() >= payload["expires_at"]:
                        return {"status": "changed"}
                    # Use the existing lead-journal write/qualification core in
                    # this transaction. The new event is never a recipient grant.
                    event_id = payload["event_id"]
                    lead_id = identity("lead", session.account_id, payload["workflow_id"], "owner", event_id)
                    if blocked(db, session.account_id, lead_id) or blocked(db, session.account_id, event_id):
                        return {"status": "changed"}
                    result = _write(db, session, config, payload)
                # Commit succeeded. Return only the local saved fact and masked
                # ID, never input contact data or a provider receipt.
                with session.store.read_db(timeout=0.05) as db:
                    row = db.execute(
                        "SELECT account_id,workflow_id,source,source_event,digest,fields,qualification,stage FROM lead_records WHERE id=?",
                        (lead_id,),
                    ).fetchone()
                    audited = db.execute(
                        "SELECT 1 FROM activity WHERE account_id=? AND event='lead-intake' AND detail=? LIMIT 1",
                        (
                            session.account_id,
                            encode({"lead_id": lead_id, "source": "owner", "event_id": event_id}),
                        ),
                    ).fetchone()
                    if (
                        row is None
                        or audited is None
                        or not _binding(session, scope, generation, db)
                        or row["account_id"] != session.account_id
                        or row["workflow_id"] != payload["workflow_id"]
                        or row["source"] != "owner"
                        or row["source_event"] != event_id
                        or row["digest"] != identity("owner", event_id, payload["fields"])
                        or row["fields"] != encode(payload["fields"])
                        or json.loads(row["qualification"])["status"] != result
                        or row["stage"] != result
                        or blocked(db, session.account_id, lead_id)
                        or blocked(db, session.account_id, event_id)
                    ):
                        return {"status": "unconfirmed"}
                return {"status": "saved", "lead_label": "…" + lead_id[-6:], "qualification": result}
            except _INVALID:
                return {"status": "unconfirmed"}


def _write(db, session, config, payload):
    # Shared core hook added with production integration. Kept separate so no
    # provider/model path or alternative durable lead format is introduced.
    from .leads import _record_reviewed_owner_intake

    return _record_reviewed_owner_intake(
        db, session.store, session.account_id, config, payload["event_id"], payload["fields"]
    )


def prepare(session, scope, generation, workflow_id, revision, fields):
    if (
        type(workflow_id) is not str
        or not _WORKFLOW.fullmatch(workflow_id)
        or type(revision) is not int
        or revision < 1
    ):
        return None
    try:
        values = _inputs(fields)
        with session.lock:
            with session.store.read_db(timeout=0.05) as db:
                if not _binding(session, scope, generation, db):
                    return None
                config = _selected(session, db, workflow_id, revision)
                if config is None:
                    return None
            now = session.store.clock()
            if not math.isfinite(now):
                return None
            payload = {
                "scope": scope,
                "generation": generation,
                "workflow_id": workflow_id,
                "revision": revision,
                "config_digest": sha256(encode(config).encode()).hexdigest(),
                "fields": values,
                "event_id": "studio-" + secrets.token_hex(16),
                "expires_at": now + PROOF_LIFETIME,
            }
            with session.store.read_db(timeout=0.05) as db:
                if (
                    not _binding(session, scope, generation, db)
                    or _selected(session, db, workflow_id, revision) != config
                ):
                    return None
            return IntakePreview(session, payload)
    except _INVALID:
        return None
