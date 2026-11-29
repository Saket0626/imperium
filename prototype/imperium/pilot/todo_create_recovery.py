"""Explicit owner-read reconciliation of one previously issued Microsoft To Do task.

Never claims an action for dispatch, submits a POST, searches by title, renews
original approval, or exposes a provider ID to conversation/audit. The caller
must hold an exact freshly accepted one-use owner review and supply a repeatable
current authorization predicate until the read result commits (or retires).
"""

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
import sqlite3
import threading

from .contracts import ProviderError
from .google import _unique_json_object, _reject_json_constant
from .microsoft_todo_create_provider import (
    CREATE,
    PROVIDER,
    MicrosoftTodoCreateConnector,
    MicrosoftTodoCreateGrant,
    TodoCreateApproval,
    canonical_arguments,
    receipt_matches,
)
from .microsoft_todo_provider import list_id
from .local_review import _turn_matches
from .privacy import blocked
from .presence import current_db, private_action
from .store import _action_digest, encode
from . import studio_todo_create as host, todo_create_admission

_ID = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_DIGEST = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_ERRORS = (
    ProviderError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    OSError,
    sqlite3.Error,
    OverflowError,
    RecursionError,
)
_ACTIVE_LOCK = threading.Lock()
_ACTIVE: set[tuple[str, str, str]] = set()
AUDIT = "todo-create-reconciled"
AUDIT_DETAIL = {"source": "local-owner-read-reconciliation", "verified": True}


def _number(value):
    return type(value) in (int, float) and abs(value) <= 253402300799 and math.isfinite(value)


def _allow(authorized):
    try:
        return callable(authorized) and authorized() is True
    except Exception:
        return False


def _json(value):
    return json.loads(value, object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant)


@dataclass(frozen=True, repr=False)
class _Central:
    # All central row bytes, approval/original source are bound before any GET.
    row: dict = field(repr=False)
    args: dict = field(repr=False)
    approved_at: float


@dataclass(frozen=True, repr=False)
class _Recovery:
    central: _Central = field(repr=False)
    grant: MicrosoftTodoCreateGrant = field(repr=False)
    approval: TodoCreateApproval = field(repr=False)
    task_id: str = field(repr=False)


def _central(session, db, action_id, digest, scope, generation):
    """Caller holds session lock; all central checks share the transaction."""
    store, owner = session.store, session.account_id
    now = store.clock()
    if (
        type(action_id) is not str
        or not _ID.fullmatch(action_id)
        or type(digest) is not str
        or not _DIGEST.fullmatch(digest)
        or type(generation) is not int
        or generation < 0
        or generation != session.generation
        or session.busy
        or session.listening_context is not None
        or not _number(now)
        or not host._normal_scope(session, db, scope)
    ):
        return None
    row = db.execute(
        "SELECT t.* FROM tasks t JOIN accounts a ON a.id=t.account_id WHERE t.id=? AND t.account_id=? AND t.epoch=? AND a.epoch=t.epoch AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local' AND t.kind='action'",
        (action_id, owner, session.epoch),
    ).fetchone()
    if row is None:
        return None
    row = dict(row)
    # Never race a live lease. An issuing crash with expired lease is still
    # uncertain and we may reconcile its exact accepted ID without claiming.
    if (
        row.get("stage") != "issuing"
        or not (
            row["state"] == "uncertain"
            and row.get("lease") is None
            or row["state"] == "running"
            and type(row.get("lease")) is str
            and _number(row.get("lease_until"))
            and row["lease_until"] <= now
        )
        or row.get("action_digest") != digest
        or row.get("approval_binding") is not None
    ):
        return None
    envelope = _json(row["args"])
    if (
        type(envelope) is not dict
        or envelope.get("name") != CREATE
        or envelope.get("approval_required") is not True
        or "messages_binding" in envelope
        or "lead_workflow" in envelope
        or _action_digest(owner, action_id, envelope) != digest
    ):
        return None
    args = canonical_arguments(CREATE, envelope.get("arguments"))
    if args != envelope.get("arguments"):
        return None
    binding = envelope.get("todo_create_binding")
    if not todo_create_admission.current(db, owner, binding):
        return None
    marker = envelope.get("local_review")
    if type(marker) is not dict:
        return None
    if (
        not _turn_matches(db, owner, action_id, marker, now, require_live_turn=False)
        or blocked(db, owner, action_id)
        or private_action(db, owner, action_id)
        or not current_db(db, owner, marker["event_id"])
        or db.execute("SELECT 1 FROM revision_holds WHERE target_id=?", (action_id,)).fetchone() is not None
    ):
        return None
    # A previous owner cancellation fences a mutation, not this newly
    # authorized read of an already-accepted ID. Preserve its audit unchanged.
    source = db.execute(
        "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
        (owner, marker["event_id"]),
    ).fetchall()
    if len(source) != 1 or host.arguments(source[0][0]) != args:
        return None
    proposals = db.execute(
        "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='channel-proposal' AND detail=? LIMIT 2",
        (owner, action_id, encode({"source": "local-browser", "event_id": marker["event_id"]})),
    ).fetchall()
    reviewed = db.execute(
        "SELECT created FROM activity WHERE account_id=? AND task_id=? AND event='local-review-approved' AND detail=? LIMIT 2",
        (owner, action_id, encode({"digest": digest, "source": marker})),
    ).fetchall()
    if (
        len(proposals) != 1
        or len(reviewed) != 1
        or not _number(reviewed[0][0])
        or not reviewed[0][0] <= now
        or row.get("approved_until") != reviewed[0][0] + 120
    ):
        return None
    if (
        db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event=? LIMIT 1",
            (owner, action_id, AUDIT),
        ).fetchone()
        is not None
    ):
        return None
    return _Central(row, envelope, reviewed[0][0])


def _protected(session, central):
    pilot, owner = session.pilot, session.account_id
    grant = host.grant_current(pilot, owner)
    if type(grant) is not MicrosoftTodoCreateGrant or grant.expires_at <= session.store.clock():
        return None
    args = central.args["arguments"]
    if (
        central.args.get("todo_create_binding")
        != {"revision": grant.revision, "admission_epoch": grant.account_epoch}
        or args["list_id"] not in grant.list_ids
    ):
        return None
    journal = pilot.todo_create_journal
    action_id = central.row["id"]
    approval = journal.recover(owner, action_id)
    expected = TodoCreateApproval(
        action_id,
        owner,
        grant.subject,
        grant.tenant_id,
        grant.revision,
        grant.account_epoch,
        central.row["epoch"],
        central.args["local_review"]["session_id"],
        central.row["action_digest"][:32],
        args["list_id"],
        args["title"],
        args.get("due_utc"),
        central.approved_at,
        min(central.approved_at + 120, grant.expires_at),
    )
    # Historical approval is compared exactly; expiry does not authorize a
    # fresh mutation and is not a prerequisite for explicit GET-only recovery.
    if type(approval) is not TodoCreateApproval or approval != expected:
        return None
    state = journal.status(approval)
    if type(state) is not dict or state.get("state") not in {"accepted", "verified"}:
        return None
    selected = list_id(state.get("task_id"))
    return _Recovery(central, grant, approval, selected)


def _snapshot(session, action_id, digest, scope, generation):
    try:
        with session.lock, session.store.read_db() as db:
            central = _central(session, db, action_id, digest, scope, generation)
        if central is None:
            return None
        return _protected(session, central)
    except _ERRORS:
        return None


def eligible(session, task, scope, generation):
    """Owner Activity hint only; no provider request, grant/ID reveal or authority."""
    try:
        candidate = dict(task)
        if candidate.get("account_id") != session.account_id or candidate.get("epoch") != session.epoch:
            return False
        proof = _snapshot(session, candidate.get("id"), candidate.get("action_digest"), scope, generation)
        return bool(
            proof is not None
            and proof.central.row["state"] == candidate.get("state")
            and proof.central.row["stage"] == candidate.get("stage")
            and proof.central.args
            == (candidate["args"] if type(candidate["args"]) is dict else _json(candidate["args"]))
        )
    except _ERRORS:
        return False


def _same(current, initial):
    return current is not None and initial is not None and current == initial


def _finalize(session, proof, evidence, digest, scope, generation, authorized):
    store, owner = session.store, session.account_id
    action_id = proof.central.row["id"]
    result = {
        "provider": PROVIDER,
        "operation": CREATE,
        "verified": True,
        "retrieved_at": evidence.retrieved_at,
        "provider_accepted": True,
        "externally_verified": True,
    }
    if not host.central_receipt_matches(result) or evidence.data.get("reconciliation") is not True:
        return False
    # The UI review liveness callback must not acquire an inverse work/session
    # lock; it is a repeatable current token check supplied by the host.
    with session.lock, store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not _allow(authorized):
            return False
        central = _central(session, db, action_id, digest, scope, generation)
        if central != proof.central:
            return False
        current = _protected(session, central)
        if (
            not _same(current, proof)
            or not receipt_matches(
                proof.grant, proof.approval, evidence, session.pilot.todo_create_journal, now=store.clock()
            )
            or not _allow(authorized)
        ):
            return False
        row = central.row
        # Central transaction serializes competing completions. Match the
        # exact original state/lease/digest/epoch, never requeue, reapprove,
        # alter original action arguments, or overwrite historical messages.
        changed = db.execute(
            "UPDATE tasks SET state='verified',result=?,error=NULL,lease=NULL,lease_until=NULL WHERE id=? AND account_id=? AND epoch=? AND action_digest=? AND args=? AND state=? AND stage='issuing' AND lease IS ? AND lease_until IS ? AND result IS ?",
            (
                encode(result),
                action_id,
                owner,
                session.epoch,
                digest,
                row["args"],
                row["state"],
                row["lease"],
                row["lease_until"],
                row["result"],
            ),
        ).rowcount
        if changed != 1:
            return False
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
            (owner, action_id, AUDIT, encode(AUDIT_DETAIL), store.clock()),
        )
        return True


def reconcile(session, action_id, digest, scope, generation, *, authorized):
    """Explicit GET-only exact-ID reconciliation; closed outcome code.

    The caller claims and retires its one-use review separately. No old owner
    button or ordinary transcript grants this read. Never retry a POST.
    """
    if not _allow(authorized):
        return "unavailable"
    try:
        if type(action_id) is not str or not _ID.fullmatch(action_id):
            return "unavailable"
        key = (str(Path(session.store.path).resolve()), session.account_id, action_id)
    except _ERRORS:
        return "unavailable"
    # A second request must not race the same encrypted latest receipt.
    with _ACTIVE_LOCK:
        if key in _ACTIVE:
            return "busy"
        _ACTIVE.add(key)
    connector = None
    try:
        proof = _snapshot(session, action_id, digest, scope, generation)
        if proof is None or not _allow(authorized):
            return "unavailable"

        def current():
            return _allow(authorized) and _same(
                _snapshot(session, action_id, digest, scope, generation), proof
            )

        if not current():
            return "unavailable"
        connector = MicrosoftTodoCreateConnector(
            session.account_id,
            proof.grant.subject,
            proof.grant.tenant_id,
            proof.grant.revision,
            proof.grant.account_epoch,
            lambda account: host.grant_current(session.pilot, account),
            session.pilot.todo_create_journal,
            clock=session.store.clock,
        )
        try:
            evidence = connector.reconcile(
                CREATE,
                proof.approval.args,
                action_id,
                current,
                approval=proof.approval,
                read_only_reviewed=True,
            )
        except _ERRORS:
            return "uncertain" if current() else "unavailable"
        if not current():
            return "unavailable"
        if not _finalize(session, proof, evidence, digest, scope, generation, authorized):
            return "uncertain" if current() else "unavailable"
        # A Stop or connection change after a valid commit cannot erase the
        # observed receipt, but must suppress a late browser success claim.
        with session.lock, session.store.read_db() as db:
            if (
                not _allow(authorized)
                or session.generation != generation
                or not host._normal_scope(session, db, scope)
                or not todo_create_admission.current(
                    db, session.account_id, proof.central.args["todo_create_binding"]
                )
            ):
                return "unavailable"
        return "verified"
    except _ERRORS:
        return "uncertain" if _allow(authorized) else "unavailable"
    finally:
        if connector is not None:
            connector.close()
        with _ACTIVE_LOCK:
            _ACTIVE.discard(key)


def reply_for_status(status):
    return {
        "verified": "I verified that the previously submitted Microsoft To Do task exists. I did not create another task.",
        "uncertain": "I couldn't verify the earlier Microsoft To Do task. Its outcome is still uncertain; I did not submit it again.",
        "unavailable": "That exact task check isn't available now. No new task was submitted.",
        "busy": "That exact task is already being checked. No new task was submitted.",
    }.get(status)
