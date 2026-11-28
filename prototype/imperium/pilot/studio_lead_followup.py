"""Explicit local follow-up draft for a qualified, never-linked owner lead.

This is deliberately NOT a broker proposal. Existing lead proposal execution
can create a waiting action and SMS outbox, neither of which this route is
authorized to do. It only returns a one-use literal draft to an explicit local
owner review for manual copy. No task, approval, send, or provider request.
The local draft does not require or inspect any connected provider, credential,
capability or grant; it has no external execution authority.
"""

from __future__ import annotations

from hashlib import sha256
import hmac
import json
import re
import secrets

from .contracts import ProviderError
from .google import CAPABILITIES, _validate, validate_mail_destination
from .leads import _destination_allowed, _email, _qualify
from .store import encode
from .studio_lead_intake import PROOF_LIFETIME, _binding, _INVALID
from .studio_lead_lifecycle import _select

VERSION = "studio-lead-followup-draft-v1"
OPERATION = "gmail.send"
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_WORKFLOW = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_MASK = re.compile(r"…[a-f0-9]{6}\Z")
_ERRORS = _INVALID + (OverflowError,)


def _hash(value):
    return sha256(encode(value).encode()).hexdigest()


def _target(session, db, workflow_id, lead_label, updated_at):
    selected = _select(db, session, workflow_id, lead_label, updated_at)
    if selected is None:
        return None
    row, config, revision = selected
    email = eligible_recipient(row, config, session.store.clock())
    return (row, config, revision, email) if email is not None else None


def eligible_recipient(row, config, now):
    """Only called for an independently verified never-linked local row."""
    if (
        not config["enabled"]
        or now >= config.get("expires_at", float("inf"))
        or "owner" not in config["allowed_sources"]
    ):
        return None
    fields, proof = json.loads(row["fields"]), json.loads(row["latest_evidence"])
    email = fields.get("email")
    saved = json.loads(row["qualification"])
    if (
        not email
        or _email(email) != email
        or not _destination_allowed(config, OPERATION, {"to": email})
        or saved["status"] != "qualified"
        or row["stage"] != "qualified"
        or _qualify(fields, proof, config)["status"] != "qualified"
    ):
        return None
    try:
        validate_mail_destination(OPERATION, {"to": email})
    except ProviderError:
        return None
    return email


def _literal(to, subject, body):
    args = {"to": to, "subject": subject, "body": body}
    _validate(args, CAPABILITIES[OPERATION]["parameters"])
    validate_mail_destination(OPERATION, args)
    if not subject.strip() or not body.strip() or any(ord(char) < 32 for char in subject):
        raise ProviderError("invalid-followup-draft")
    encode(args).encode("utf-8")
    return args


class FollowupDraft:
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
            return False
        target = _target(session, db, payload["workflow_id"], payload["lead_label"], payload["updated_at"])
        if target is None:
            return False
        row, config, revision, email = target
        return (
            row["id"] == payload["lead_id"]
            and _hash(row) == payload["record_digest"]
            and _hash(config) == payload["config_digest"]
            and revision == payload["revision"]
            and email == payload["to"]
        )

    def _view(self, payload):
        return {
            "version": VERSION,
            "scope": payload["scope"],
            "generation": payload["generation"],
            "workflow_id": payload["workflow_id"],
            "lead_label": payload["lead_label"],
            "updated_at": payload["updated_at"],
            "revision": payload["revision"],
            "phase": payload["phase"],
            "recipient": payload["to"],
            "subject": payload.get("subject"),
            "body": payload.get("body"),
            "expires_at": payload["expires_at"],
            "digest": self._digest,
            "effect": "local-draft-only",
        }

    def view(self):
        session = self._session
        try:
            with session.lock, session.store.read_db(timeout=0.05) as db:
                if not self._current(db, self._payload):
                    self.retire()
                    return None
                return self._view(self._payload)
        except _ERRORS:
            self.retire()
            return None

    def _matches(self, session, scope, generation, digest, payload, phase):
        return (
            session is self._session
            and payload is not None
            and type(scope) is int
            and scope == payload["scope"]
            and type(generation) is int
            and generation == payload["generation"]
            and type(digest) is str
            and bool(_DIGEST.fullmatch(digest))
            and hmac.compare_digest(digest, self._digest)
            and payload["phase"] == phase
        )

    def compose(self, session, scope, generation, digest, subject, body):
        """Literal owner fields only; no model-generated recipient or message."""
        with self._session.lock:
            payload = self._payload
            if not self._matches(session, scope, generation, digest, payload, "entry"):
                self.retire()
                return None
            try:
                args = _literal(payload["to"], subject, body)
                with session.store.read_db(timeout=0.05) as db:
                    if not self._current(db, payload):
                        self.retire()
                        return None
                    self._payload = payload | {
                        "subject": args["subject"],
                        "body": args["body"],
                        "phase": "review",
                    }
                    self._digest = self._signed(self._payload)
                    return self._view(self._payload)
            except _ERRORS:
                self.retire()
                return None

    def release(self, session, scope, generation, digest):
        """Return one exact local draft, never approve, persist, or enqueue it."""
        with self._session.lock:
            payload = self._payload
            self.retire()
            if not self._matches(session, scope, generation, digest, payload, "review"):
                return {"status": "changed"}
            try:
                # Two fresh owner/record/config snapshots. This local draft
                # has no provider dependency or transaction writing authority.
                for _ in range(2):
                    with session.store.read_db(timeout=0.05) as db:
                        if not self._current(db, payload):
                            return {"status": "changed"}
                return {
                    "status": "draft-ready",
                    "effect": "local-draft-only",
                    "recipient": payload["to"],
                    "subject": payload["subject"],
                    "body": payload["body"],
                }
            except _ERRORS:
                return {"status": "changed"}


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
        with session.lock:
            with session.store.read_db(timeout=0.05) as db:
                if not _binding(session, scope, generation, db):
                    return None
                target = _target(session, db, workflow_id, lead_label, updated_at)
                if target is None:
                    return None
                row, config, revision, email = target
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
                    "to": email,
                    "phase": "entry",
                    "expires_at": session.store.clock() + PROOF_LIFETIME,
                    "nonce": secrets.token_hex(16),
                }
            slot = FollowupDraft(session, payload)
            return slot if slot.view() is not None else None
    except _ERRORS:
        return None
