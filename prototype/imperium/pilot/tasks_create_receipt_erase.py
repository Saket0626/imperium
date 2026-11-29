"""Owner-local deletion of one protected Google Tasks create receipt.

No provider authorization or API is consulted. The original central action,
owner-authored form, generic outcome, and permanent replay fences remain.
"""

import argparse
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys

from .contracts import ProviderError
from .google import _unique_json_object, _reject_json_constant
from .google_tasks_create_journal import TaskCreateJournal
from .google_tasks_create_provider import CREATE, TaskCreateApproval, canonical_arguments, _digest
from .google_tasks_create_setup import KEY_PATTERN, _key_material, _no_reparse, _worker_lock
from .google_tasks_provider import _ACCOUNT, _SUBJECT
from .presence import private_action
from .privacy import blocked
from .store import Store, _action_digest, encode
from . import studio_tasks_create as host

_ID = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_HASH = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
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
_JOURNAL = "google-tasks-create/google-tasks-create-operations.sqlite3"
AUDIT = "tasks-create-receipt-erased"
AUDIT_DETAIL = {"source": "local-owner-receipt-erasure", "protected_receipt_erased": True}


def _json(value):
    return json.loads(value, object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant)


def _number(value):
    return type(value) in (int, float) and abs(value) <= 253402300799 and math.isfinite(value)


@dataclass(frozen=True, repr=False)
class _Central:
    owner: dict
    scope: dict | None
    row: dict
    envelope: dict
    approval_time: float


@dataclass(frozen=True, repr=False)
class _Protected:
    approval: TaskCreateApproval | None
    state: dict


def _central(store, db, account_id, action_id):
    owner = db.execute(
        "SELECT * FROM accounts WHERE id=? AND enabled=1 AND provisioned=1 AND sms_provider!='local'",
        (account_id,),
    ).fetchone()
    scope = db.execute("SELECT * FROM company_state WHERE account_id=?", (account_id,)).fetchone()
    if owner is None or scope is not None and (scope["enabled"] or scope["muted"]):
        return None
    row = db.execute(
        "SELECT * FROM tasks WHERE id=? AND account_id=? AND kind='action'", (action_id, account_id)
    ).fetchone()
    if row is None:
        return None
    row = dict(row)
    # Only settled provider-boundary outcomes are covered. No active lease,
    # no proposal/queue mutation, no cancellation or revision resurrection.
    if (
        row["state"] not in {"verified", "uncertain"}
        or row["stage"] != "issuing"
        or row["lease"] is not None
        or row["lease_until"] is not None
        and not _number(row["lease_until"])
        or row["approval_binding"] is not None
        or not isinstance(row["action_digest"], str)
        or not _HASH.fullmatch(row["action_digest"])
        or db.execute("SELECT 1 FROM revision_holds WHERE target_id=?", (action_id,)).fetchone() is not None
        or blocked(db, account_id, action_id)
        or private_action(db, account_id, action_id)
    ):
        return None
    envelope = _json(row["args"])
    if (
        type(envelope) is not dict
        or envelope.get("name") != CREATE
        or envelope.get("approval_required") is not True
        or "messages_binding" in envelope
        or "lead_workflow" in envelope
        or _action_digest(account_id, action_id, envelope) != row["action_digest"]
    ):
        return None
    if canonical_arguments(CREATE, envelope.get("arguments")) != envelope.get("arguments"):
        return None
    binding = envelope.get("tasks_create_binding")
    marker = envelope.get("local_review")
    if (
        type(binding) is not dict
        or set(binding) != {"revision", "admission_epoch"}
        or type(binding["revision"]) is not int
        or binding["revision"] <= 0
        or type(binding["admission_epoch"]) is not int
        or binding["admission_epoch"] < 0
        or type(marker) is not dict
        or set(marker) != {"session_id", "generation", "event_id"}
        or type(marker["session_id"]) is not str
        or not _ID.fullmatch(marker["session_id"])
        or type(marker["generation"]) is not int
        or marker["generation"] < 0
        or type(marker["event_id"]) is not str
        or blocked(db, account_id, marker["event_id"])
    ):
        return None
    # Historical proof, deliberately NOT current grant/session generation. An
    # expired/revoked grant or ended original normal session need not survive.
    source = db.execute(
        "SELECT 1 FROM local_voice_turns t JOIN local_voice_sessions s ON s.id=t.session_id AND s.account_id=t.account_id JOIN normal_turns n ON n.account_id=t.account_id AND n.event_id=t.event_id WHERE t.account_id=? AND t.event_id=? AND t.session_id=? AND t.generation=? AND t.action_id=? AND s.epoch=? AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=t.account_id AND c.event_id=t.event_id)",
        (account_id, marker["event_id"], marker["session_id"], marker["generation"], action_id, row["epoch"]),
    ).fetchone()
    content = db.execute(
        "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
        (account_id, marker["event_id"]),
    ).fetchall()
    proposal = db.execute(
        "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='channel-proposal' AND detail=? LIMIT 2",
        (account_id, action_id, encode({"source": "local-browser", "event_id": marker["event_id"]})),
    ).fetchall()
    reviewed = db.execute(
        "SELECT created FROM activity WHERE account_id=? AND task_id=? AND event='local-review-approved' AND detail=? LIMIT 2",
        (account_id, action_id, encode({"digest": row["action_digest"], "source": marker})),
    ).fetchall()
    if (
        source is None
        or len(content) != 1
        or host.arguments(content[0][0]) != envelope["arguments"]
        or len(proposal) != 1
        or len(reviewed) != 1
        or not _number(reviewed[0][0])
        or not _number(store.clock())
        or reviewed[0][0] > store.clock()
        or row["approved_until"] != reviewed[0][0] + 120
    ):
        return None
    if row["state"] == "verified" and not host.central_receipt_matches(_json(row["result"])):
        return None
    return _Central(dict(owner), dict(scope) if scope is not None else None, row, envelope, reviewed[0][0])


def _protected(journal, proof):
    row, args = proof.row, proof.envelope["arguments"]
    marker, binding = proof.envelope["local_review"], proof.envelope["tasks_create_binding"]
    try:
        approval = journal.recover(row["account_id"], row["id"])
    except ProviderError as error:
        if error.code != "tasks-create-content-erased":
            raise
        # Erased content cannot authenticate historical subject/expiry again;
        # match both permanent replay keys and exact tombstone shape instead.
        if not _tombstone(journal, row["account_id"], row["id"], marker, row["action_digest"]):
            return None
        return _Protected(None, {"state": "erased"})
    if approval is None:
        return _Protected(None, {"state": "missing"})
    if (
        type(approval) is not TaskCreateApproval
        or type(approval.subject) is not str
        or not _SUBJECT.fullmatch(approval.subject)
        or not _number(approval.expires_at)
        or not proof.approval_time < approval.expires_at <= proof.approval_time + 120
    ):
        return None
    expected = TaskCreateApproval(
        row["id"],
        row["account_id"],
        approval.subject,
        binding["revision"],
        binding["admission_epoch"],
        row["epoch"],
        marker["session_id"],
        row["action_digest"][:32],
        args["tasklist_id"],
        args["title"],
        args.get("due_date"),
        proof.approval_time,
        approval.expires_at,
    )
    if approval != expected:
        return None
    state = journal.status(approval)
    if type(state) is not dict:
        return None
    if row["state"] == "verified":
        if state["state"] != "verified" or state["last_verified_at"] != _json(row["result"])["retrieved_at"]:
            return None
    elif state["state"] not in {"issuing", "uncertain", "accepted", "verified"}:
        return None
    return _Protected(approval, state)


def _tombstone(journal, account_id, action_id, marker, digest):
    with journal._db() as db:
        tombstone = db.execute(
            "SELECT review_key,digest,state,payload FROM create_operations WHERE operation_key=?",
            (_digest([account_id, action_id]),),
        ).fetchone()
    return (
        tombstone is not None
        and tombstone[0] == _digest([account_id, marker["session_id"], digest[:32]])
        and isinstance(tombstone[1], str)
        and bool(_HASH.fullmatch(tombstone[1]))
        and tombstone[2:] == ("erased", None)
    )


def _audit_rows(db, account_id, action_id):
    return db.execute(
        "SELECT detail FROM activity WHERE account_id=? AND task_id=? AND event=? LIMIT 2",
        (account_id, action_id, AUDIT),
    ).fetchall()


def _record_audit(db, store, account_id, action_id):
    rows = _audit_rows(db, account_id, action_id)
    if not rows:
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
            (account_id, action_id, AUDIT, encode(AUDIT_DETAIL), store.clock()),
        )
        return True
    return len(rows) == 1 and rows[0][0] == encode(AUDIT_DETAIL)


def receipt_erased(db, journal, account_id, action_id):
    """Exact current Activity tombstone proof; caller owns owner/scope gate."""
    try:
        if (
            type(journal) is not TaskCreateJournal
            or not _ACCOUNT.fullmatch(account_id)
            or not _ID.fullmatch(action_id)
        ):
            return False
        row = db.execute(
            "SELECT args,action_digest,stage,state,kind FROM tasks WHERE id=? AND account_id=?",
            (action_id, account_id),
        ).fetchone()
        if (
            row is None
            or row["kind"] != "action"
            or row["stage"] != "issuing"
            or row["state"] not in {"verified", "uncertain"}
        ):
            return False
        envelope = _json(row["args"])
        digest = row["action_digest"]
        if (
            envelope.get("name") != CREATE
            or not _HASH.fullmatch(digest)
            or _action_digest(account_id, action_id, envelope) != digest
        ):
            return False
        marker = envelope.get("local_review")
        audit = _audit_rows(db, account_id, action_id)
        return bool(
            type(marker) is dict
            and _tombstone(journal, account_id, action_id, marker, digest)
            and len(audit) == 1
            and audit[0][0] == encode(AUDIT_DETAIL)
        )
    except _ERRORS:
        return False


def erase_receipt(store, journal, account_id, action_id, *, confirm, _held_lock=None):
    """Explicit operator confirmation; no provider reads or central mutations."""
    lock = None
    owned = False
    try:
        if (
            type(account_id) is not str
            or not _ACCOUNT.fullmatch(account_id)
            or type(action_id) is not str
            or not _ID.fullmatch(action_id)
            or not callable(confirm)
            or type(journal) is not TaskCreateJournal
            or type(store) is not Store
        ):
            return "unavailable"
        state = Path(store.path).absolute().parent
        if (
            Path(store.path).absolute() != state / "pilot.sqlite3"
            or journal.path.absolute() != state / _JOURNAL
        ):
            return "unavailable"
        _no_reparse(Path(store.path).absolute())
        _no_reparse(journal.path.absolute())
        lock, owned = _worker_lock(state, _held_lock)
        with store.read_db() as db:
            initial = _central(store, db, account_id, action_id)
        if initial is None:
            return "unavailable"
        protected = _protected(journal, initial)
        if protected is None:
            return "unavailable"
        already_erased = protected.state["state"] == "erased"
        if protected.state["state"] == "missing":
            return "no-protected-record"
        # Confirm only operator-local action ID and generic central state. No
        # subject, title, list or provider-created task ID reaches the terminal.
        if not already_erased and confirm(action_id, initial.row["state"]) is not True:
            return "cancelled"
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                lock.stream is None
                or lock.stream.closed
                or _central(store, db, account_id, action_id) != initial
                or _protected(journal, initial) != protected
            ):
                return "unavailable"
            # This separate encrypted transaction commits a tombstone, while
            # the central writer lock fences current scope/account changes.
            if already_erased:
                return "already-erased" if _record_audit(db, store, account_id, action_id) else "unavailable"
            if (
                protected.approval is None
                or _audit_rows(db, account_id, action_id)
                or not journal.erase(protected.approval)
            ):
                return "unavailable"
            erased = _protected(journal, initial)
            return (
                "erased"
                if erased is not None
                and erased.state["state"] == "erased"
                and _record_audit(db, store, account_id, action_id)
                else "unavailable"
            )
    except _ERRORS:
        return "unavailable"
    finally:
        if owned and lock is not None:
            lock.close()


def _config_key(config):
    profile = config.get("google_tasks_create")
    if (
        type(config.get("version")) is not int
        or config["version"] != 1
        or type(profile) is not dict
        or type(profile.get("enabled")) is not bool
        or profile.get("operations") != [CREATE]
        or set(profile) - {"enabled", "operations", "client_id", "client_secrets_file", "encryption_key_env"}
    ):
        return None
    ref = profile.get("encryption_key_env")
    if type(ref) is not str or not re.fullmatch(KEY_PATTERN, ref):
        return None
    if any(
        name != "google_tasks_create"
        and type(other) is dict
        and type(other.get("encryption_key_env")) is str
        and other["encryption_key_env"].upper().startswith("VANCE_GOOGLE_TASKS_CREATE_")
        for name, other in config.items()
    ):
        return None
    key = os.environ.get(ref, "")
    return key if re.fullmatch(r"[A-Za-z0-9_-]{43}=", key) and _key_material(key) is not None else None


def _confirm(action_id, state):
    print("Local action:", action_id, "Historical outcome:", state)
    print(
        "Irreversibly remove this action’s encrypted local provider receipt, including any saved Google task ID and verification details?"
    )
    print(
        "The original action outcome, audit and owner-authored form remain. Any unresolved duplicate block remains; a removed ID can no longer be reconciled."
    )
    print("This neither deletes a Google task nor erases a whole conversation or forensic backups.")
    return input(f"Type ERASE LOCAL RECEIPT {action_id} to confirm: ") == f"ERASE LOCAL RECEIPT {action_id}"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Private local deletion of one protected Google Tasks create receipt (no Google request)."
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument("--action-id", required=True)
    args = parser.parse_args(argv)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Receipt erasure requires a private interactive owner-local terminal.", file=sys.stderr)
        return 1
    lock = None
    try:
        if not _ACCOUNT.fullmatch(args.account) or not _ID.fullmatch(args.action_id):
            raise ValueError()
        path = args.config.absolute()
        _no_reparse(path)
        config = _json(path.read_text(encoding="utf-8-sig"))
        key = _config_key(config)
        if key is None:
            raise ValueError()
        state = Path(config.get("state_directory", ".vance"))
        state = (path.parent / state).absolute()
        _no_reparse(state / "pilot.sqlite3")
        _no_reparse(state / _JOURNAL)
        if not (state / "pilot.sqlite3").is_file() or not (state / _JOURNAL).is_file():
            raise ValueError()
        lock, _ = _worker_lock(state)
        result = erase_receipt(
            Store(state / "pilot.sqlite3"),
            TaskCreateJournal(state / "google-tasks-create", key),
            args.account,
            args.action_id,
            confirm=_confirm,
            _held_lock=lock,
        )
    except (EOFError, KeyboardInterrupt):
        result = "cancelled"
    except _ERRORS:
        result = "unavailable"
    finally:
        if lock is not None:
            lock.close()
    print(
        {
            "erased": "Protected local receipt removed. Replay tombstones remain.",
            "already-erased": "Protected local receipt already removed. Replay tombstones remain.",
            "cancelled": "Local receipt erasure cancelled.",
            "no-protected-record": "No matching protected operation record found.",
            "unavailable": "Local receipt erasure not confirmed; verify the exact local action, current normal owner scope and existing protected journal/key.",
        }[result]
    )
    print("No Google request was made. Original central action and conversation data were not deleted.")
    return 0 if result in {"erased", "already-erased"} else 1


if __name__ == "__main__":
    sys.exit(main())
