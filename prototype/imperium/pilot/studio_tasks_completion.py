"""Owner Studio-only independent task completion review and durable execution.

No production configuration constructs this service; explicit test admission
is required, separate from readonly, create and date-correction grants.
"""

from dataclasses import dataclass
import re
import secrets
import sqlite3
import time

from . import google_tasks_completion_provider as p
from . import studio_tasks_reschedule as shared
from . import google_tasks_provider as read
from .tasks_reschedule_admission import source_current as create_source_current
from .contracts import ProviderError
from .store import encode, identity, utc

_OPERATION = p.COMPLETE
_BINDING = "tasks_completion_binding"
_MARKER = "studio_completion_review"
_ID = re.compile(r"[a-f0-9]{32}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_ERR = (ProviderError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, OSError)


def _binding(grant):
    return {"revision": grant.revision, "account_epoch": grant.account_epoch}


class Service:
    """Deliberately not wired from production config; purpose-specific admission only."""

    def __init__(self, owner, manager, journal, connector_factory):
        if type(journal) is not p.CompletionJournal or not callable(connector_factory):
            raise ValueError("completion-explicit-protected-service-required")
        self.owner, self.manager, self.journal, self.factory = owner, manager, journal, connector_factory

    def admit_fixture(self, pilot, grant):
        """Trusted test setup only; explicit independent authority, no OAuth or provider effect."""
        if (
            type(grant) is not p.CompletionGrant
            or grant.account_id != self.owner
            or not grant.tasklist_ids
            or self.manager.load(self.owner) != grant
        ):
            raise ProviderError("tasks-completion-grant-unavailable")
        p.valid_grant(grant, self.owner, grant.subject, grant.tasklist_ids[0], pilot.store.clock())
        with pilot.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            owner = db.execute(
                "SELECT epoch,enabled,provisioned FROM accounts WHERE id=?", (self.owner,)
            ).fetchone()
            if (
                owner is None
                or not owner["enabled"]
                or not owner["provisioned"]
                or owner["epoch"] != grant.account_epoch
            ):
                raise ProviderError("tasks-completion-grant-unavailable")
            db.execute(
                "CREATE TABLE IF NOT EXISTS tasks_completion_admission(account_id TEXT PRIMARY KEY,revision INTEGER NOT NULL,account_epoch INTEGER NOT NULL)"
            )
            old = db.execute(
                "SELECT revision FROM tasks_completion_admission WHERE account_id=?", (self.owner,)
            ).fetchone()
            if old and old[0] >= grant.revision:
                raise ProviderError("tasks-completion-admission-stale")
            db.execute(
                "INSERT OR REPLACE INTO tasks_completion_admission VALUES(?,?,?)",
                (self.owner, grant.revision, grant.account_epoch),
            )

    def current(self, db, owner, grant):
        if type(grant) is not p.CompletionGrant or owner != self.owner:
            return False
        try:
            account = db.execute(
                "SELECT epoch,enabled,provisioned,sms_provider FROM accounts WHERE id=?", (owner,)
            ).fetchone()
            row = db.execute(
                "SELECT revision,account_epoch FROM tasks_completion_admission WHERE account_id=?", (owner,)
            ).fetchone()
            return bool(
                account
                and account["enabled"]
                and account["provisioned"]
                and account["sms_provider"] != "local"
                and account["epoch"] == grant.account_epoch
                and row
                and dict(row) == _binding(grant)
            )
        except sqlite3.Error:
            return False

    def grant(self, pilot, owner):
        if owner != self.owner or pilot.owner_offline:
            return None
        try:
            grant = self.manager.load(owner)
            if type(grant) is not p.CompletionGrant or not grant.tasklist_ids:
                return None
            p.valid_grant(grant, owner, grant.subject, grant.tasklist_ids[0], pilot.store.clock())
            with pilot.store.read_db() as db:
                return grant if self.current(db, owner, grant) else None
        except _ERR:
            return None

    def source(self, pilot, owner, action):
        if owner != self.owner or getattr(pilot, "tasks_create_journal", None) is None:
            raise ProviderError("tasks-completion-source-unavailable")

        def central(approval, state):
            with pilot.store.read_db() as db:
                return create_source_current(db, owner, approval, state)

        return p.source_reference(pilot.tasks_create_journal, owner, action, central_current=central)

    def connector(self, pilot, grant):
        connector = self.factory(
            grant.account_id,
            grant.subject,
            grant.revision,
            grant.account_epoch,
            lambda owner: self.grant(pilot, owner),
            lambda owner, action: self.source(pilot, owner, action),
            self.journal,
            clock=pilot.store.clock,
        )
        if not isinstance(connector, p.GoogleTasksCompletionConnector):
            raise ProviderError("tasks-completion-connector-unavailable")
        return connector


def service(pilot):
    value = getattr(pilot, "tasks_completion_service", None)
    return value if type(value) is Service and not pilot.owner_offline else None


def _pending(db, owner, source, *, exclude=None):
    return (
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name') IN ('tasks.task.complete','tasks.task.reschedule') "
            "AND json_extract(args,'$.arguments.source_operation_id')=? AND (? IS NULL OR id!=?) "
            "AND state IN ('proposed','waiting','running','uncertain','verified') LIMIT 1",
            (owner, source, exclude, exclude),
        ).fetchone()
        is not None
    )


def _source_task(session, action, digest=None):
    svc = service(session.pilot)
    if not svc:
        return None
    try:
        with session.store.read_db() as db:
            task = shared._task(db, session.account_id, action)
            if (
                not task
                or task["args"].get("name") != "tasks.task.create"
                or task["state"] != "verified"
                or (digest is not None and task["action_digest"] != digest)
            ):
                return None
        grant = svc.grant(session.pilot, session.account_id)
        source = svc.source(session.pilot, session.account_id, action)
        if not grant or source.subject != grant.subject or source.tasklist_id not in grant.tasklist_ids:
            return None
        return task, source
    except _ERR:
        return None


def _central_args(approval):
    return {
        "name": _OPERATION,
        "arguments": approval.args,
        "approval_required": True,
        _BINDING: {"revision": approval.preview.revision, "account_epoch": approval.preview.admission_epoch},
        _MARKER: {
            "session_id": approval.preview.session_id,
            "review_id": approval.preview.review_id,
            "review_digest": approval.preview.digest,
        },
    }


def _central_current(db, task, approval, grant, svc, now, *, recovery=False):
    if (
        type(approval) is not p.CompletionApproval
        or task is None
        or task["id"] != approval.operation_id
        or task["account_id"] != approval.account_id
        or task["args"] != _central_args(approval)
        or task["epoch"] != approval.preview.task_epoch
        or not svc.current(db, approval.account_id, grant)
        or (not recovery and (task["approved_until"] is None or task["approved_until"] <= now))
        or not db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='studio-completion-approved' AND detail=?",
            (
                approval.account_id,
                approval.operation_id,
                encode({"digest": task["action_digest"], "review_digest": approval.preview.digest}),
            ),
        ).fetchone()
    ):
        return False
    try:
        p._approval(approval, grant, approval.args, now, recovery=recovery)
        return True
    except _ERR:
        return False


def _summary(evidence):
    return {
        "provider": p.PROVIDER,
        "operation": _OPERATION,
        "verified": True,
        "retrieved_at": evidence.retrieved_at,
        "provider_accepted": evidence.data["provider_accepted"],
        "externally_verified": True,
        "outcome": evidence.data["outcome"],
        "status": "completed",
    }


def _valid_summary(value):
    return (
        type(value) is dict
        and set(value)
        == {
            "provider",
            "operation",
            "verified",
            "retrieved_at",
            "provider_accepted",
            "externally_verified",
            "outcome",
            "status",
        }
        and value["provider"] == p.PROVIDER
        and value["operation"] == _OPERATION
        and value["verified"] is True
        and value["externally_verified"] is True
        and value["outcome"] in {"verified", "observed"}
        and value["provider_accepted"] is (value["outcome"] == "verified")
        and value["status"] == "completed"
        and read._timestamp(value["retrieved_at"]) == value["retrieved_at"]
    )


@dataclass
class Offer:
    action: str
    digest: str
    scope: int
    generation: int
    preview: p.CompletionPreview


class Broker:
    def __init__(self, session):
        self.session = session
        self.offer = None
        self.recovery = None

    def clear(self):
        self.offer = self.recovery = None

    def current(self, scope, generation, authorized, *, work=False):
        s = self.session
        try:
            if authorized() is not True:
                return False
            with s.lock, s.store.read_db() as db:
                return (
                    shared._normal(s, db, scope, generation, require_generation=not work)
                    and service(s.pilot) is not None
                )
        except _ERR:
            return False

    def preview(self, action, digest, scope, generation, authorized):
        self.clear()
        s = self.session
        svc = service(s.pilot)
        if not svc or not self.current(scope, generation, authorized) or not shared._hex(digest, _DIGEST):
            return "unavailable", None
        try:
            selected = _source_task(s, action, digest)
            if not selected:
                return "unavailable", None
            with s.store.read_db() as db:
                if _pending(db, s.account_id, action):
                    return "unavailable", None
            grant = svc.grant(s.pilot, s.account_id)
            if not grant:
                return "unavailable", None
            connector = svc.connector(s.pilot, grant)
            try:
                preview = connector.preview(
                    {"source_operation_id": action},
                    lambda: self.current(scope, generation, authorized),
                    task_epoch=s.epoch,
                    session_id=s.id,
                    review_id=secrets.token_hex(16),
                    read_only_reviewed=True,
                )
            finally:
                connector.close()
            if not self.current(scope, generation, authorized) or _source_task(s, action, digest) is None:
                return "unavailable", None
            self.offer = Offer(action, digest, scope, generation, preview)
            return "review", {
                "token": preview.review_id,
                "review_digest": preview.digest,
                "title": preview.source.original_title,
                "due_date": preview.source.original_due_date,
                "before_status": "needsAction",
                "after_status": "completed",
                "version": preview.expected_etag,
                "expires_at": preview.expires_at,
            }
        except ProviderError as error:
            return (
                ("already-completed", None)
                if error.code == "tasks-completion-already-completed"
                else ("unavailable", None)
            )
        except _ERR:
            return "unavailable", None

    def cancel(self, action, digest, token, review_digest, scope, generation):
        o = self.offer
        if (
            o
            and (o.action, o.digest, o.scope, o.generation) == (action, digest, scope, generation)
            and (
                token is None
                and review_digest is None
                or (o.preview.review_id, o.preview.digest) == (token, review_digest)
            )
        ):
            self.offer = None

    def _reserve(self, approval, offer, grant, authorized):
        s = self.session
        svc = service(s.pilot)
        now = s.store.clock()
        lease = secrets.token_hex(16)
        if (
            not svc
            or not self.current(offer.scope, offer.generation, authorized)
            or not _source_task(s, offer.action, offer.digest)
        ):
            return None
        with s.lock, s.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            source = shared._task(db, s.account_id, offer.action)
            if (
                not shared._normal(s, db, offer.scope, offer.generation)
                or authorized() is not True
                or not source
                or source["action_digest"] != offer.digest
                or source["state"] != "verified"
                or not svc.current(db, s.account_id, grant)
                or _pending(db, s.account_id, offer.action)
                or approval.expires_at <= now
            ):
                return None
            action = s.store._enqueue(
                db,
                s.account_id,
                "action",
                _central_args(approval),
                "studio-completion:" + approval.review_id,
                state="running",
                expires=approval.expires_at,
                approved_until=approval.expires_at,
            )
            if action != approval.operation_id:
                return None
            if (
                db.execute(
                    "UPDATE tasks SET lease=?,lease_until=?,attempts=1 WHERE id=? AND state='running' AND lease IS NULL",
                    (lease, now + 90, action),
                ).rowcount
                != 1
            ):
                raise ProviderError("tasks-completion-reservation-changed")
            task = shared._task(db, s.account_id, action)
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                (
                    s.account_id,
                    action,
                    "studio-completion-approved",
                    encode({"digest": task["action_digest"], "review_digest": approval.preview.digest}),
                    now,
                ),
            )
        return action, lease

    def _dispatch_current(
        self, action, lease, approval, scope, generation, authorized, *, issuing=False, recovery=False
    ):
        s = self.session
        svc = service(s.pilot)
        now = s.store.clock()
        if (
            not svc
            or not self.current(scope, generation, authorized, work=True)
            or not _source_task(s, approval.args["source_operation_id"])
        ):
            return False
        try:
            grant = svc.grant(s.pilot, s.account_id)
            if not grant:
                return False
            with s.lock, s.store.db() as db:
                if issuing:
                    db.execute("BEGIN IMMEDIATE")
                task = shared._task(db, s.account_id, action)
                if (
                    not task
                    or task["state"] != "running"
                    or task["lease"] != lease
                    or task["lease_until"] <= now
                    or not shared._normal(s, db, scope, generation, require_generation=False)
                    or not _central_current(db, task, approval, grant, svc, now, recovery=recovery)
                    or _pending(db, s.account_id, approval.args["source_operation_id"], exclude=action)
                ):
                    return False
                if issuing:
                    return (
                        db.execute(
                            "UPDATE tasks SET stage='issuing' WHERE id=? AND lease=? AND state='running' AND stage='ready'",
                            (action, lease),
                        ).rowcount
                        == 1
                    )
                return True
        except _ERR:
            return False

    def _settle(self, action, lease, approval, summary=None, *, recovery=False):
        s = self.session
        svc = service(s.pilot)
        now = s.store.clock()
        grant = svc.grant(s.pilot, s.account_id) if svc else None
        source_ok = bool(svc and _source_task(s, approval.args["source_operation_id"]))
        with s.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            task = shared._task(db, s.account_id, action)
            if not task or task["lease"] != lease or task["state"] != "running":
                return "uncertain"
            try:
                proof = svc.journal.status(approval) if svc else None
            except _ERR:
                proof = None
            if (
                summary is not None
                and _valid_summary(summary)
                and svc
                and grant
                and source_ok
                and _central_current(db, task, approval, grant, svc, now, recovery=True)
            ):
                state, status, error = "verified", summary["outcome"], None
            elif (
                recovery
                or task["stage"] == "issuing"
                and not (proof and proof["state"] in {"rejected", "not-dispatched"})
            ):
                state, status, error = "uncertain", "uncertain", "tasks-completion-outcome-unconfirmed"
                summary = None
            else:
                state, status, error = "failed", "failed", "tasks-completion-not-dispatched"
                summary = None
            db.execute(
                "UPDATE tasks SET state=?,result=?,error=?,lease=NULL,lease_until=NULL WHERE id=? AND lease=? AND state='running'",
                (state, encode(summary) if summary else None, error, action, lease),
            )
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                (
                    s.account_id,
                    action,
                    state,
                    encode({"source": "studio-completion", "outcome": status}),
                    now,
                ),
            )
            return status

    def confirm(
        self,
        action,
        digest,
        token,
        review_digest,
        scope,
        generation,
        confirmed,
        authorized,
        *,
        work_authorized=None,
    ):
        offer = self.offer
        self.offer = None
        s = self.session
        svc = service(s.pilot)
        if (
            not svc
            or not offer
            or confirmed is not True
            or (
                offer.action,
                offer.digest,
                offer.scope,
                offer.generation,
                offer.preview.review_id,
                offer.preview.digest,
            )
            != (action, digest, scope, generation, token, review_digest)
            or not self.current(scope, generation, authorized)
        ):
            return "unavailable", None
        try:
            grant = svc.grant(s.pilot, s.account_id)
            if not grant:
                return "unavailable", None
            op = identity(s.account_id, "action", "studio-completion:" + token)
            approval = p.approve(
                grant,
                op,
                offer.preview,
                review_digest=review_digest,
                owner_confirmed=True,
                now=s.store.clock(),
            )
            reserved = self._reserve(approval, offer, grant, authorized)
            if not reserved:
                return "changed", None
        except _ERR:
            return "unavailable", None
        action, lease = reserved
        work_authorized = authorized if work_authorized is None else work_authorized
        summary = None
        try:
            connector = svc.connector(s.pilot, grant)
            try:

                def current():
                    return self._dispatch_current(action, lease, approval, scope, generation, work_authorized)

                evidence = connector.execute(
                    _OPERATION,
                    approval.args,
                    action,
                    current,
                    approval=approval,
                    before_patch=lambda: self._dispatch_current(
                        action, lease, approval, scope, generation, work_authorized, issuing=True
                    ),
                )
                if current() and p.receipt_matches(
                    grant, approval, evidence, svc.journal, now=s.store.clock()
                ):
                    summary = _summary(evidence)
            finally:
                connector.close()
        except _ERR:
            pass
        return self._settle(action, lease, approval, summary), action

    def recovery_offer(self, action, digest, scope, generation, authorized):
        self.recovery = None
        s = self.session
        svc = service(s.pilot)
        if not svc or not self.current(scope, generation, authorized):
            return None
        try:
            grant = svc.grant(s.pilot, s.account_id)
            approval = svc.journal.recover(s.account_id, action) if grant else None
            if approval is None or not _source_task(s, approval.args["source_operation_id"]):
                return None
            with s.store.read_db() as db:
                task = shared._task(db, s.account_id, action)
                if (
                    not task
                    or task["action_digest"] != digest
                    or task["state"] != "uncertain"
                    or task["stage"] != "issuing"
                    or not _central_current(db, task, approval, grant, svc, s.store.clock(), recovery=True)
                ):
                    return None
            token = secrets.token_hex(16)
            self.recovery = (action, digest, scope, generation, token, time.monotonic() + 60)
            return token
        except _ERR:
            return None

    def reconcile(self, action, digest, token, scope, generation, authorized, *, work_authorized=None):
        offer = self.recovery
        self.recovery = None
        s = self.session
        svc = service(s.pilot)
        if (
            not svc
            or not offer
            or offer[:5] != (action, digest, scope, generation, token)
            or offer[5] <= time.monotonic()
            or not self.current(scope, generation, authorized)
        ):
            return "unavailable", None
        try:
            grant = svc.grant(s.pilot, s.account_id)
            approval = svc.journal.recover(s.account_id, action) if grant else None
            if approval is None or not _source_task(s, approval.args["source_operation_id"]):
                return "unavailable", None
            lease = secrets.token_hex(16)
            now = s.store.clock()
            with s.lock, s.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                task = shared._task(db, s.account_id, action)
                if (
                    not task
                    or task["action_digest"] != digest
                    or task["state"] != "uncertain"
                    or task["stage"] != "issuing"
                    or not shared._normal(s, db, scope, generation)
                    or not _central_current(db, task, approval, grant, svc, now, recovery=True)
                ):
                    return "unavailable", None
                if (
                    db.execute(
                        "UPDATE tasks SET state='running',lease=?,lease_until=? WHERE id=? AND state='uncertain'",
                        (lease, now + 90, action),
                    ).rowcount
                    != 1
                ):
                    return "unavailable", None
                db.execute(
                    "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                    (
                        s.account_id,
                        action,
                        "studio-completion-reconcile-reviewed",
                        encode({"digest": digest}),
                        now,
                    ),
                )
        except _ERR:
            return "unavailable", None
        work_authorized = authorized if work_authorized is None else work_authorized
        summary = None
        try:
            connector = svc.connector(s.pilot, grant)
            try:

                def current():
                    return self._dispatch_current(
                        action, lease, approval, scope, generation, work_authorized, recovery=True
                    )

                evidence = connector.reconcile(
                    _OPERATION, approval.args, action, current, approval=approval, read_only_reviewed=True
                )
                if current() and p.receipt_matches(
                    grant, approval, evidence, svc.journal, now=s.store.clock()
                ):
                    summary = _summary(evidence)
            finally:
                connector.close()
        except _ERR:
            pass
        return self._settle(action, lease, approval, summary, recovery=True), action


def settle_abandoned(store, owner):
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE tasks SET state=CASE WHEN stage='issuing' THEN 'uncertain' ELSE 'failed' END,error='tasks-completion-worker-lost',lease=NULL,lease_until=NULL "
            "WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')='tasks.task.complete' AND state='running' AND lease_until<=?",
            (owner, store.clock()),
        )


def detail(session, action, scope, *, recover=True):
    svc = service(session.pilot)
    if not svc:
        return None
    try:
        if recover:
            settle_abandoned(session.store, session.account_id)
        with session.lock, session.store.read_db() as db:
            if not shared._normal(session, db, scope, session.generation):
                return None
            task = shared._task(db, session.account_id, action)
        if not task:
            return None
        op = task["args"].get("name")
        if op == "tasks.task.create":
            selected = _source_task(session, action)
            if not selected:
                return None
            source = selected[1]
            with session.store.read_db() as db:
                eligible = not _pending(db, session.account_id, action)
            args = {"title": source.original_title, "due_date": source.original_due_date}
            result = task["result"]
            receipt = "Verified saved creation of this exact ordinary task."
            extra = {"tasks_completion": {"mode": "complete"}} if eligible else {}
        elif op == _OPERATION:
            grant = svc.grant(session.pilot, session.account_id)
            approval = svc.journal.recover(session.account_id, action) if grant else None
            result = None
            receipt = None
            args = {}
            extra = {}
            if approval and _source_task(session, approval.args["source_operation_id"]):
                with session.store.read_db() as db:
                    current = _central_current(
                        db, task, approval, grant, svc, session.store.clock(), recovery=True
                    )
                if current:
                    state = svc.journal.status(approval)
                    candidate = task["result"]
                    result = (
                        candidate
                        if (
                            _valid_summary(candidate)
                            and state
                            and state["state"] == candidate["outcome"]
                            and state["last_verified_at"] == candidate["retrieved_at"]
                            and (state["accepted_etag"] is not None) == candidate["provider_accepted"]
                        )
                        else None
                    )
                    if result:
                        receipt = (
                            "Google Tasks accepted the completion and I independently verified it."
                            if result["provider_accepted"]
                            else "The selected task is marked completed. I could not verify whether our earlier request caused it."
                        )
                else:
                    extra = {"completion_evidence_unavailable": True}
            else:
                extra = {"completion_evidence_unavailable": True}
        else:
            return None
        return {
            "action_id": action,
            "digest": task["action_digest"],
            "scope": scope,
            "operation": op,
            "arguments": args,
            "state": task["state"],
            "stage": task["stage"],
            "created_at": utc(task["created"]),
            "error": task["error"],
            "verified": task["state"] == "verified" and result is not None,
            "receipt": receipt,
            "result": result,
            "read_only": True,
            **extra,
        }
    except _ERR:
        return None


def activities(session, scope):
    if not service(session.pilot):
        return []
    try:
        settle_abandoned(session.store, session.account_id)
        with session.store.read_db() as db:
            if not shared._normal(session, db, scope, session.generation):
                return []
            rows = db.execute(
                "SELECT id,created,COALESCE((SELECT MAX(a.created) FROM activity a WHERE a.task_id=t.id AND a.account_id=t.account_id),created) AS updated "
                "FROM tasks t WHERE account_id=? AND kind='action' AND json_extract(args,'$.name') IN ('tasks.task.create',?) ORDER BY updated DESC LIMIT 12",
                (session.account_id, _OPERATION),
            ).fetchall()
        out = []
        for row in rows:
            value = detail(session, row["id"], scope, recover=False)
            if value:
                out.append(
                    {
                        "id": row["id"],
                        "operation": value["operation"],
                        "state": value["state"],
                        "stage": value["stage"],
                        "created_at": value["created_at"],
                        "updated_at": utc(row["updated"]),
                        "approval_required": False,
                        "details_available": True,
                    }
                )
        return out
    except _ERR:
        return []
