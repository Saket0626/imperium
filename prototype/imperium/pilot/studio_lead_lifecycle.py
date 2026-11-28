"""Exact local owner lead correction/removal before any linked action exists.

Only the Studio-created owner journal is mutable here. Existing action history,
Gmail imports, provider receipts and external effects are never changed.
"""

from __future__ import annotations

from hashlib import sha256
import hmac
import json
import re
import secrets

from .contracts import Evidence, ProviderError
from .leads import OWNER_LEAD_TOMBSTONES, _config, _qualify, owner_lead_tombstoned as tombstoned
from .privacy import _table, blocked
from .store import encode, identity, utc
from .studio_lead_intake import PROOF_LIFETIME, _binding, _inputs, _INVALID
from .studio_lead_queue import MAX_LEADS, MAX_WORKFLOWS, _lead, _workflow

VERSION = "studio-lead-lifecycle-v1"
_WORKFLOW = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_MASK = re.compile(r"…[a-f0-9]{6}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_EVENT = re.compile(r"studio-[a-f0-9]{32}\Z")
_ERRORS = _INVALID + (OverflowError,)


def _hash(value):
    return sha256(encode(value).encode()).hexdigest()


def _eligible(db, session, row, workflows, now):
    """A never-linked, valid Studio-created owner record, not only a recent link."""
    if not _table(db, "lead_actions") or not _lead(db, session, row, workflows, now, False):
        return False
    if not _EVENT.fullmatch(row["source_event"]) or tombstoned(db, session.account_id, row["id"]):
        return False
    try:
        values = json.loads(row["fields"])
        initial, latest = json.loads(row["evidence"]), json.loads(row["latest_evidence"])
        qualification = json.loads(row["qualification"])
        if (
            _inputs(values) != values
            or initial["data"]
            not in ({"source": "local-owner-input"}, {"source": "local-owner-input", "channel": "studio"})
            or latest["data"]
            not in (
                {"source": "local-owner-input"},
                {"source": "local-owner-input", "channel": "studio"},
                {"source": "local-owner-correction", "channel": "studio"},
            )
            or row["stage"] != qualification["status"]
        ):
            return False
    except _ERRORS:
        return False
    # Legacy Studio-format records used the same owner evidence as the CLI.
    # Require their exact original local audit and event/record identity;
    # no independent creation-channel claim follows from this compatibility.
    audits = db.execute(
        "SELECT 1 FROM activity WHERE account_id=? AND event='lead-intake' AND detail=? AND created=? LIMIT 2",
        (
            session.account_id,
            encode({"lead_id": row["id"], "source": "owner", "event_id": row["source_event"]}),
            row["created"],
        ),
    ).fetchall()
    if len(audits) != 1:
        return False
    # Even a cancelled/failed/old-epoch link must be preserved. Also refuse a
    # surviving broker task or generic action audit referencing a broken link.
    if db.execute("SELECT 1 FROM lead_actions WHERE lead_id=? LIMIT 1", (row["id"],)).fetchone():
        return False
    if db.execute(
        "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.lead_workflow.lead_id')=? LIMIT 1",
        (session.account_id, row["id"]),
    ).fetchone():
        return False
    return not db.execute(
        "SELECT 1 FROM activity WHERE account_id=? AND event='lead-action-proposed' AND json_extract(detail,'$.lead_id')=? LIMIT 1",
        (session.account_id, row["id"]),
    ).fetchone()


def _select(db, session, workflow_id, lead_label, updated_at):
    if not _table(db, "lead_workflows") or not _table(db, "lead_records"):
        return None
    now = session.store.clock()
    workflow_rows = db.execute(
        "SELECT id,revision,config FROM lead_workflows WHERE account_id=? ORDER BY id LIMIT ?",
        (session.account_id, MAX_WORKFLOWS),
    ).fetchall()
    workflows = {row["id"]: item for row in workflow_rows if (item := _workflow(row, now))}
    config_row = next(
        (row for row in workflow_rows if row["id"] == workflow_id and workflow_id in workflows), None
    )
    if config_row is None:
        return None
    # Resolve only within the same bounded queue page. A colliding masked
    # label and time is ambiguous, and never resolved by a guess.
    rows = db.execute(
        "SELECT * FROM lead_records r WHERE account_id=? AND source='owner' AND workflow_id IN (SELECT value FROM json_each(?)) "
        "AND NOT EXISTS(SELECT 1 FROM privacy_items p WHERE p.account_id=r.account_id AND p.item_id IN (r.id,r.source_event)) "
        "ORDER BY updated DESC,id DESC LIMIT ?",
        (session.account_id, encode(list(workflows)), MAX_LEADS),
    ).fetchall()
    matches = [
        row
        for row in rows
        if row["workflow_id"] == workflow_id
        and "…" + row["id"][-6:] == lead_label
        and utc(row["updated"]) == updated_at
    ]
    if len(matches) != 1 or not _eligible(db, session, matches[0], workflows, now):
        return None
    return dict(matches[0]), _config(json.loads(config_row["config"])), config_row["revision"]


class LifecycleSelection:
    """One exact inspected record, then one exact reviewed correction/removal."""

    def __init__(self, session, payload):
        self._session = session
        self._payload = payload
        self._digest = self._signed(payload)

    def _signed(self, payload):
        session = self._session
        return _hash([VERSION, session.id, session.account_id, session.epoch, payload])

    def retire(self):
        with self._session.lock:
            self._payload = None

    def _current(self, db, payload):
        session = self._session
        if (
            payload is None
            or session.store.clock() >= payload["expires_at"]
            or not _binding(session, payload["scope"], payload["generation"], db)
        ):
            return None
        selected = _select(db, session, payload["workflow_id"], payload["lead_label"], payload["updated_at"])
        if selected is None:
            return None
        row, config, revision = selected
        if (
            row["id"] != payload["lead_id"]
            or _hash(row) != payload["record_digest"]
            or revision != payload["revision"]
            or _hash(config) != payload["config_digest"]
        ):
            return None
        return row, config

    def _view(self, payload, row):
        return {
            "version": VERSION,
            "scope": payload["scope"],
            "generation": payload["generation"],
            "workflow_id": payload["workflow_id"],
            "lead_label": payload["lead_label"],
            "revision": payload["revision"],
            "updated_at": payload["updated_at"],
            "operation": payload["operation"],
            "current_fields": json.loads(row["fields"]),
            "proposed_fields": dict(payload["proposed_fields"])
            if payload["operation"] == "correct"
            else None,
            "expires_at": payload["expires_at"],
            "digest": self._digest,
        }

    def view(self):
        """Explicit current literal record/review only, never a queue projection."""
        session = self._session
        try:
            with session.lock, session.store.read_db(timeout=0.05) as db:
                payload = self._payload
                current = self._current(db, payload)
                if current is None:
                    self.retire()
                    return None
                return self._view(payload, current[0])
        except _ERRORS:
            self.retire()
            return None

    def review(self, session, scope, generation, digest, operation, fields=None):
        """Turn one explicit inspection into an exact change review; no write."""
        with self._session.lock:
            payload = self._payload
            if (
                not self._matches(session, scope, generation, digest, payload, {"inspect"})
                or type(operation) is not str
                or operation not in {"correct", "remove"}
            ):
                self.retire()
                return None
            try:
                proposed = _inputs(fields) if operation == "correct" else None
                if operation == "remove" and fields is not None:
                    raise ProviderError("unexpected-delete-fields")
                with session.store.read_db(timeout=0.05) as db:
                    current = self._current(db, payload)
                    if current is None or proposed == json.loads(current[0]["fields"]):
                        self.retire()
                        return None
                    self._payload = payload | {"operation": operation, "proposed_fields": proposed}
                    self._digest = self._signed(self._payload)
                    return self._view(self._payload, current[0])
            except _ERRORS:
                self.retire()
                return None

    def _matches(self, session, scope, generation, digest, payload, operations):
        return (
            session is self._session
            and payload is not None
            and type(scope) is int
            and payload["scope"] == scope
            and type(generation) is int
            and payload["generation"] == generation
            and type(digest) is str
            and bool(_DIGEST.fullmatch(digest))
            and hmac.compare_digest(self._digest, digest)
            and payload["operation"] in operations
        )

    def confirm(self, session, scope, generation, digest):
        """Confirm once, with exact active owner/config/record CAS and no action."""
        with self._session.lock:
            payload = self._payload
            self.retire()
            if not self._matches(session, scope, generation, digest, payload, {"correct", "remove"}):
                return {"status": "changed"}
            try:
                with session.store.db() as db:
                    # This is local live-journal deletion, not forensic/media
                    # erasure or independent backup deletion. No provider call.
                    db.execute("PRAGMA secure_delete=ON")
                    db.execute("BEGIN IMMEDIATE")
                    current = self._current(db, payload)
                    if current is None:
                        return {"status": "changed"}
                    row, config = current
                    result, audit = _mutate(db, session, payload, row, config)
                with session.store.read_db(timeout=0.05) as db:
                    if not _binding(session, scope, generation, db) or not _verified(
                        db, session, payload, result, audit
                    ):
                        return {"status": "unconfirmed"}
                return result
            except _ERRORS:
                return {"status": "unconfirmed"}


def _mutate(db, session, payload, row, config):
    now = session.store.clock()
    lead_id = row["id"]
    audit = {
        "lead_id": lead_id,
        "workflow_id": row["workflow_id"],
        "source": "owner",
        "operation": payload["operation"],
    }
    if payload["operation"] == "remove":
        db.execute(OWNER_LEAD_TOMBSTONES)
        db.execute("INSERT INTO owner_lead_tombstones VALUES(?,?,?)", (session.account_id, lead_id, now))
        changed = db.execute(
            "DELETE FROM lead_records WHERE account_id=? AND id=? AND digest=?",
            (session.account_id, lead_id, row["digest"]),
        )
        status = {"status": "removed", "lead_label": payload["lead_label"]}
    else:
        fields = payload["proposed_fields"]
        proof = Evidence(
            "owner",
            "lead.intake",
            row["source_event"],
            utc(now),
            {"source": "local-owner-correction", "channel": "studio"},
        ).as_dict()
        qualification = _qualify(fields, proof, config)
        digest = identity("owner", row["source_event"], fields)
        changed = db.execute(
            "UPDATE lead_records SET digest=?,fields=?,latest_evidence=?,qualification=?,stage=?,updated=? WHERE account_id=? AND id=? AND digest=?",
            (
                digest,
                encode(fields),
                encode(proof),
                encode(qualification),
                qualification["status"],
                now,
                session.account_id,
                lead_id,
                row["digest"],
            ),
        )
        status = {
            "status": "corrected",
            "lead_label": payload["lead_label"],
            "qualification": qualification["status"],
        }
    if changed.rowcount != 1:
        raise ProviderError("lead-lifecycle-changed")
    db.execute(
        "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'studio-lead-lifecycle',?,?)",
        (session.account_id, encode(audit), now),
    )
    return status, audit


def _verified(db, session, payload, result, audit):
    lead_id = payload["lead_id"]
    row = db.execute(
        "SELECT * FROM lead_records WHERE account_id=? AND id=?", (session.account_id, lead_id)
    ).fetchone()
    logged = db.execute(
        "SELECT 1 FROM activity WHERE account_id=? AND event='studio-lead-lifecycle' AND detail=? LIMIT 1",
        (session.account_id, encode(audit)),
    ).fetchone()
    if not logged:
        return False
    if result["status"] == "removed":
        return row is None and tombstoned(db, session.account_id, lead_id)
    return (
        row is not None
        and not tombstoned(db, session.account_id, lead_id)
        and not blocked(db, session.account_id, lead_id)
        and not blocked(db, session.account_id, row["source_event"])
        and row["digest"] == identity("owner", row["source_event"], payload["proposed_fields"])
        and row["fields"] == encode(payload["proposed_fields"])
        and json.loads(row["qualification"])["status"] == result["qualification"]
        and row["stage"] == result["qualification"]
    )


def prepare(session, scope, generation, workflow_id, lead_label, updated_at):
    if (
        type(workflow_id) is not str
        or not _WORKFLOW.fullmatch(workflow_id)
        or type(lead_label) is not str
        or not _MASK.fullmatch(lead_label)
        or type(updated_at) is not str
        or len(updated_at) > 40
    ):
        return None
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            if not _binding(session, scope, generation, db):
                return None
            selected = _select(db, session, workflow_id, lead_label, updated_at)
            if selected is None:
                return None
            row, config, revision = selected
            payload = {
                "scope": scope,
                "generation": generation,
                "workflow_id": workflow_id,
                "lead_label": lead_label,
                "updated_at": updated_at,
                "lead_id": row["id"],
                "record_digest": _hash(row),
                "config_digest": _hash(config),
                "revision": revision,
                "operation": "inspect",
                "proposed_fields": None,
                "expires_at": session.store.clock() + PROOF_LIFETIME,
                "nonce": secrets.token_hex(16),
            }
        return LifecycleSelection(session, payload)
    except _ERRORS:
        return None
