"""Exact local removal of settled protected completion receipts; no provider calls."""

from pathlib import Path
import re
import sqlite3

from . import google_tasks_completion_provider as p
from . import studio_tasks_completion as host
from . import studio_tasks_reschedule as shared
from .google_tasks_create_provider import _digest
from .google_tasks_create_setup import _worker_lock, _no_reparse
from .google_tasks_provider import _ACCOUNT
from .contracts import ProviderError
from .store import Store, encode

_AUDIT = "tasks-completion-receipt-erased"
_DETAIL = {"source": "local-owner-receipt-erasure", "protected_receipt_erased": True}
_ID = re.compile(r"[a-f0-9]{32}\Z")
_HASH = re.compile(r"[a-f0-9]{64}\Z")
_ERR = (ProviderError, ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error)


def _central(db, owner, action):
    account = db.execute(
        "SELECT epoch FROM accounts WHERE id=? AND enabled=1 AND provisioned=1 AND sms_provider!='local'",
        (owner,),
    ).fetchone()
    company = db.execute(
        "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (owner,)
    ).fetchone()
    task = shared._task(db, owner, action)
    if (
        not account
        or (company and (company["enabled"] or company["muted"]))
        or not task
        or task["args"].get("name") != p.COMPLETE
        or task["state"] != "verified"
        or task["stage"] != "issuing"
        or task["lease"] is not None
        or task["lease_until"] is not None
        or not host._valid_summary(task["result"])
    ):
        return None
    marker = task["args"].get("studio_completion_review")
    if (
        type(marker) is not dict
        or set(marker) != {"session_id", "review_id", "review_digest", "approval_digest"}
        or not shared._hex(marker["session_id"], _ID)
        or not shared._hex(marker["review_id"], _ID)
        or not shared._hex(marker["review_digest"], _HASH)
        or not shared._hex(marker["approval_digest"], _HASH)
    ):
        return None
    audit = db.execute(
        "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='studio-completion-approved' AND detail=? LIMIT 2",
        (owner, action, encode({"digest": task["action_digest"], "review_digest": marker["review_digest"]})),
    ).fetchall()
    if len(audit) != 1:
        return None
    return (account["epoch"], tuple(company) if company else None, task)


def _tombstone(journal, owner, action, marker):
    with journal._db() as db:
        row = db.execute(
            "SELECT review_key,digest,state,payload FROM reschedule_operations WHERE operation_key=?",
            (_digest([owner, action]),),
        ).fetchone()
    return bool(
        row
        and row[0] == _digest([owner, marker["session_id"], marker["review_id"]])
        and row[1] == marker["approval_digest"]
        and row[2:] == ("erased", None)
    )


def _protected(journal, owner, action, task):
    marker = task["args"]["studio_completion_review"]
    try:
        approval = journal.recover(owner, action)
    except ProviderError as error:
        if error.code == "tasks-reschedule-content-erased" and _tombstone(journal, owner, action, marker):
            return ("erased", None)
        raise
    if not approval or approval.account_id != owner or approval.operation_id != action:
        return None
    if (
        task["args"] != host._central_args(approval)
        or task["epoch"] != approval.preview.task_epoch
        or task["approved_until"] != approval.expires_at
    ):
        return None
    state = journal.status(approval)
    result = task["result"]
    if (
        not state
        or state["state"] != result["outcome"]
        or state["last_verified_at"] != result["retrieved_at"]
        or (state["accepted_etag"] is not None) != result["provider_accepted"]
    ):
        return None
    return (state["state"], approval)


def receipt_erased(db, journal, owner, action):
    try:
        central = _central(db, owner, action)
        if not central or type(journal) is not p.CompletionJournal:
            return False
        return _protected(journal, owner, action, central[2]) == ("erased", None)
    except _ERR:
        return False


def erase_receipt(store, journal, owner, action, *, confirm, _held_lock=None):
    """Exact local terminal receipt deletion; historical outcome/source fence remain.

    Works after local grant revocation. Unknown outcomes cannot be erased by
    this operation. Cross-database interruption is repaired idempotently
    from the permanent protected tombstone, never by another external write.
    """
    lock, owned = None, False
    try:
        if (
            type(store) is not Store
            or type(journal) is not p.CompletionJournal
            or type(owner) is not str
            or not _ACCOUNT.fullmatch(owner)
            or type(action) is not str
            or not _ID.fullmatch(action)
            or not callable(confirm)
        ):
            return "unavailable"
        state = Path(store.path).absolute().parent
        if (
            Path(store.path).absolute() != state / "pilot.sqlite3"
            or journal.path.absolute() != state / p.NAMESPACE / journal._FILENAME
        ):
            return "unavailable"
        _no_reparse(Path(store.path).absolute())
        _no_reparse(journal.path.absolute())
        lock, owned = _worker_lock(state, _held_lock)
        with store.read_db() as db:
            initial = _central(db, owner, action)
        if not initial:
            return "unavailable"
        protected = _protected(journal, owner, action, initial[2])
        if not protected:
            return "unavailable"
        erased = protected[0] == "erased"
        if not erased and confirm(action, "verified") is not True:
            return "cancelled"
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                lock.stream is None
                or lock.stream.closed
                or _central(db, owner, action) != initial
                or _protected(journal, owner, action, initial[2]) != protected
            ):
                return "unavailable"
            rows = db.execute(
                "SELECT detail FROM activity WHERE account_id=? AND task_id=? AND event=? LIMIT 2",
                (owner, action, _AUDIT),
            ).fetchall()
            if rows and (not erased or len(rows) != 1 or rows[0][0] != encode(_DETAIL)):
                return "unavailable"
            if not erased:
                if not journal.erase(protected[1]) or not _tombstone(
                    journal, owner, action, initial[2]["args"]["studio_completion_review"]
                ):
                    return "unavailable"
            if not rows:
                db.execute(
                    "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                    (owner, action, _AUDIT, encode(_DETAIL), store.clock()),
                )
            return "already-erased" if erased else "erased"
    except _ERR:
        return "unavailable"
    finally:
        if owned and lock is not None:
            lock.close()
