"""Exact owner Activity-only Google Tasks date correction.

Only a trusted explicit service injection is wired. Production configuration
cannot construct or enable this service until live conditional-write evidence
is established. No model, carrier, general worker, or automatic reconciliation.
"""

from dataclasses import dataclass
import json
import re
import secrets
import time
import sqlite3

from . import google_tasks_reschedule_provider as p, tasks_reschedule_admission as admission
from .google_tasks_reschedule_plan import review_view
from .contracts import ProviderError
from .store import _action_digest, encode, identity, utc
from .privacy import blocked
from .presence import private_action


_ID = re.compile(r"[a-f0-9]{32}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_OPERATION = p.RESCHEDULE
_MARKER = "studio_reschedule_review"
_BINDING = "tasks_reschedule_binding"


def _hex(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def _binding(grant):
    return {"revision": grant.revision, "admission_epoch": grant.account_epoch}


def _normal(session, db, scope, generation, *, require_generation=True):
    if (
        type(scope) is not int
        or type(generation) is not int
        or scope < 0
        or generation < 0
        or (require_generation and session.generation != generation)
        or session.local_review_enabled is not True
        or session.crew_profile
        or session.owner_offline
        or session._carrier_live is not None
        or session._transport_live is None
        or session._active_session(db) is None
        or (require_generation and session.listening_context is not None)
    ):
        return False
    origin = db.execute(
        "SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)
    ).fetchone()
    company = db.execute(
        "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (session.account_id,)
    ).fetchone()
    return bool(
        origin
        and origin[0] == "normal"
        and scope == (company["generation"] if company else 0)
        and (not company or not (company["enabled"] or company["muted"]))
    )


def _task(db, owner, action):
    if not _hex(action, _ID):
        return None
    row = db.execute(
        "SELECT * FROM tasks WHERE id=? AND account_id=? AND kind='action'", (action, owner)
    ).fetchone()
    if not row:
        return None
    try:
        value = dict(row)
        value["args"] = json.loads(value["args"])
        value["result"] = json.loads(value["result"]) if value["result"] else None
        if (
            value["action_digest"] != _action_digest(owner, action, value["args"])
            or blocked(db, owner, action)
            or private_action(db, owner, action)
        ):
            return None
        return value
    except (ValueError, TypeError, KeyError):
        return None


def _central_approval(task, approval):
    if type(approval) is not p.TaskRescheduleApproval or task is None:
        return False
    try:
        args = task["args"]
        preview = approval.preview
        return (
            set(args) == {"name", "arguments", "approval_required", _BINDING, _MARKER}
            and args["name"] == _OPERATION
            and args["approval_required"] is True
            and args["arguments"] == approval.args
            and task["id"] == approval.operation_id
            and task["epoch"] == preview.task_epoch
            and task["account_id"] == preview.source.account_id
            and args[_BINDING] == {"revision": preview.revision, "admission_epoch": preview.admission_epoch}
            and args[_MARKER]
            == {
                "session_id": preview.session_id,
                "review_id": preview.review_id,
                "review_digest": preview.digest,
            }
        )
    except (AttributeError, TypeError, KeyError):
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
    }


def _valid_summary(value):
    try:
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
            }
            and value["provider"] == p.PROVIDER
            and value["operation"] == _OPERATION
            and value["verified"] is True
            and value["externally_verified"] is True
            and type(value["provider_accepted"]) is bool
            and value["outcome"] == ("verified" if value["provider_accepted"] else "observed")
            and bool(p.read._timestamp(value["retrieved_at"]))
        )
    except (ValueError, TypeError, KeyError, ProviderError):
        return False


class Service:
    """Independent injected service, not constructed by any live config path."""

    def __init__(self, owner, manager, journal, connector_factory):
        if not callable(connector_factory):
            raise ValueError("reschedule-explicit-connector-required")
        self.owner, self.manager, self.journal, self.factory = owner, manager, journal, connector_factory

    def grant(self, pilot, owner):
        if owner != self.owner or getattr(pilot, "owner_offline", False):
            return None
        try:
            grant = self.manager.load(owner)
            if (
                type(grant) is not p.GoogleTasksRescheduleGrant
                or grant.account_id != owner
                or grant.expires_at <= pilot.store.clock()
            ):
                return None
            with pilot.store.read_db() as db:
                return grant if admission.current(db, owner, _binding(grant)) else None
        except (ProviderError, OSError, ValueError, sqlite3.Error):
            return None

    def source(self, pilot, owner, action):
        if owner != self.owner or getattr(pilot, "tasks_create_journal", None) is None:
            raise ProviderError("tasks-reschedule-source-unavailable")

        def central_current(approval, state):
            with pilot.store.read_db() as db:
                return admission.source_current(db, owner, approval, state)

        return p.source_reference(pilot.tasks_create_journal, owner, action, central_current=central_current)

    def connector(self, pilot, grant):
        return self.factory(
            grant.account_id,
            grant.subject,
            grant.revision,
            grant.account_epoch,
            lambda owner: self.grant(pilot, owner),
            lambda owner, action: self.source(pilot, owner, action),
            self.journal,
            clock=pilot.store.clock,
        )


def service(pilot):
    value = getattr(pilot, "tasks_reschedule_service", None)
    return value if type(value) is Service and not getattr(pilot, "owner_offline", False) else None


def _source_task(session, action, digest=None):
    svc = service(session.pilot)
    if svc is None:
        return None
    try:
        with session.store.read_db() as db:
            task = _task(db, session.account_id, action)
            if (
                not task
                or task["args"].get("name") != "tasks.task.create"
                or task["state"] != "verified"
                or (digest is not None and task["action_digest"] != digest)
            ):
                return None
        source = svc.source(session.pilot, session.account_id, action)
        grant = svc.grant(session.pilot, session.account_id)
        if not grant or source.subject != grant.subject or source.tasklist_id not in grant.tasklist_ids:
            return None
        return task, source
    except (ProviderError, ValueError, TypeError, KeyError, sqlite3.Error, OSError):
        return None


def _source_fence(db, pilot, approval):
    try:
        source = approval.preview.source
        observed = p.source_reference(
            pilot.tasks_create_journal,
            source.account_id,
            source.source_operation_id,
            central_current=lambda record, state: admission.source_current(
                db, source.account_id, record, state
            ),
        )
        return observed == source
    except (ProviderError, ValueError, TypeError, AttributeError, KeyError, sqlite3.Error, OSError):
        return False


def _source_pending(db, owner, source):
    return (
        db.execute(
            "SELECT 1 FROM tasks WHERE account_id=? AND kind='action' AND json_extract(args,'$.name') IN ('tasks.task.reschedule','tasks.task.complete') "
            "AND json_extract(args,'$.arguments.source_operation_id')=? AND state IN ('proposed','waiting','running','uncertain','verified') LIMIT 1",
            (owner, source),
        ).fetchone()
        is not None
    )


def settle_abandoned(store, owner):
    """Central crash recovery only. No provider call or automatic retry."""
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE tasks SET state=CASE WHEN stage='issuing' THEN 'uncertain' ELSE 'failed' END,"
            "error='tasks-reschedule-worker-ended',lease=NULL,lease_until=NULL WHERE account_id=? AND kind='action' "
            "AND json_extract(args,'$.name')=? AND state='running' AND lease_until<=?",
            (owner, _OPERATION, store.clock()),
        )


def _central_record(db, task):
    try:
        args = task["args"]
        marker = args[_MARKER]
        binding = args[_BINDING]
        if (
            set(args) != {"name", "arguments", "approval_required", _BINDING, _MARKER}
            or args["name"] != _OPERATION
            or args["approval_required"] is not True
            or p.canonical_arguments(_OPERATION, args["arguments"]) != args["arguments"]
            or type(marker) is not dict
            or set(marker) != {"session_id", "review_id", "review_digest"}
            or not _hex(marker["session_id"], _ID)
            or not _hex(marker["review_id"], _ID)
            or not _hex(marker["review_digest"], _DIGEST)
            or type(binding) is not dict
            or set(binding) != {"revision", "admission_epoch"}
            or type(binding["revision"]) is not int
            or binding["revision"] <= 0
            or type(binding["admission_epoch"]) is not int
            or binding["admission_epoch"] < 0
        ):
            return False
        return (
            db.execute(
                "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='studio-reschedule-approved' AND detail=?",
                (
                    task["account_id"],
                    task["id"],
                    encode({"digest": task["action_digest"], "review_digest": marker["review_digest"]}),
                ),
            ).fetchone()
            is not None
        )
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError):
        return False


def _approved_current(db, task, approval, now, *, recovery=False):
    return bool(
        _central_approval(task, approval)
        and _central_record(db, task)
        and admission.current(db, task["account_id"], task["args"][_BINDING])
        and (recovery or (task["approved_until"] is not None and task["approved_until"] > now))
    )


@dataclass(frozen=True)
class Offer:
    action: str
    digest: str
    scope: int
    generation: int
    preview: object


class Broker:
    """Session-owned one-use RAM preview and recovery offer; central writes via exact CAS."""

    def __init__(self, session):
        self.session = session
        self.offer = None
        self.recovery = None

    def clear(self):
        self.offer = self.recovery = None

    def current(self, scope, generation, authorized, *, work=False):
        try:
            if authorized() is not True:
                return False
            with self.session.lock, self.session.store.read_db() as db:
                return (
                    _normal(self.session, db, scope, generation, require_generation=not work)
                    and service(self.session.pilot) is not None
                )
        except (sqlite3.Error, ValueError, ProviderError, OSError):
            return False

    def preview(self, action, digest, due, scope, generation, authorized):
        self.clear()
        s = self.session
        svc = service(s.pilot)
        if svc is None or not self.current(scope, generation, authorized) or not _hex(digest, _DIGEST):
            return None
        try:
            args = p.canonical_arguments(_OPERATION, {"source_operation_id": action, "new_due_date": due})
            selected = _source_task(s, action, digest)
            if not selected:
                return None
            with s.store.read_db() as db:
                if _source_pending(db, s.account_id, action):
                    return None
            grant = svc.grant(s.pilot, s.account_id)
            if not grant:
                return None
            connector = svc.connector(s.pilot, grant)
            try:
                preview = connector.preview(
                    args,
                    lambda: self.current(scope, generation, authorized),
                    task_epoch=s.epoch,
                    session_id=s.id,
                    review_id=secrets.token_hex(16),
                    read_only_reviewed=True,
                )
            finally:
                connector.close()
            view = review_view(preview)
            if (
                not view
                or not self.current(scope, generation, authorized)
                or not _source_task(s, action, digest)
            ):
                return None
            self.offer = Offer(action, digest, scope, generation, preview)
            return {
                "token": view["review_id"],
                "review_digest": view["review_digest"],
                "title": view["title"],
                "previous_due_date": view["previous_scheduled_date"],
                "new_due_date": view["new_scheduled_date"],
                "expires_at": view["expires_at"],
            }
        except (ProviderError, ValueError, TypeError, AttributeError, KeyError, sqlite3.Error, OSError):
            return None

    def cancel(self, action, digest, token, review_digest, scope, generation):
        offer = self.offer
        if (
            offer
            and (offer.action, offer.digest, offer.scope, offer.generation)
            == (action, digest, scope, generation)
            and (
                (token is None and review_digest is None)
                or (offer.preview.review_id == token and offer.preview.digest == review_digest)
            )
        ):
            self.offer = None

    def _reserve(self, approval, offer, authorized):
        s = self.session
        svc = service(s.pilot)
        store = s.store
        if svc is None or not self.current(offer.scope, offer.generation, authorized):
            return None
        if not _source_task(s, offer.action, offer.digest):
            return None
        args = {
            "name": _OPERATION,
            "arguments": approval.args,
            "approval_required": True,
            _BINDING: {
                "revision": approval.preview.revision,
                "admission_epoch": approval.preview.admission_epoch,
            },
            _MARKER: {
                "session_id": s.id,
                "review_id": approval.preview.review_id,
                "review_digest": approval.preview.digest,
            },
        }
        lease = secrets.token_hex(16)
        now = store.clock()
        with s.lock, store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            source = _task(db, s.account_id, offer.action)
            if (
                not _normal(s, db, offer.scope, offer.generation)
                or authorized() is not True
                or not source
                or source["action_digest"] != offer.digest
                or source["state"] != "verified"
                or not admission.current(db, s.account_id, args[_BINDING])
                or not _source_fence(db, s.pilot, approval)
                or _source_pending(db, s.account_id, offer.action)
                or approval.preview.expires_at <= now
            ):
                return None
            action = store._enqueue(
                db,
                s.account_id,
                "action",
                args,
                "studio-reschedule:" + approval.preview.review_id,
                state="running",
                expires=approval.preview.expires_at,
                approved_until=approval.preview.expires_at,
            )
            if action != approval.operation_id:
                return None
            updated = db.execute(
                "UPDATE tasks SET lease=?,lease_until=?,attempts=1 WHERE id=? AND account_id=? AND state='running' AND lease IS NULL",
                (lease, now + 90, action, s.account_id),
            ).rowcount
            if updated != 1:
                raise ProviderError("tasks-reschedule-reservation-changed")
            task = _task(db, s.account_id, action)
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
                (
                    s.account_id,
                    action,
                    "studio-reschedule-approved",
                    encode({"digest": task["action_digest"], "review_digest": approval.preview.digest}),
                    now,
                ),
            )
        return action, lease

    def _dispatch_current(
        self, action, lease, approval, scope, generation, authorized, *, recovery=False, issuing=False
    ):
        s = self.session
        now = s.store.clock()
        if not self.current(scope, generation, authorized, work=True):
            return False
        try:
            with s.lock, s.store.db() as db:
                if issuing:
                    db.execute("BEGIN IMMEDIATE")
                task = _task(db, s.account_id, action)
                if (
                    not task
                    or task["state"] != "running"
                    or task["lease"] != lease
                    or task["lease_until"] <= now
                    or not _normal(s, db, scope, generation, require_generation=False)
                    or (not recovery and task["epoch"] != s.epoch)
                    or not _approved_current(db, task, approval, now, recovery=recovery)
                    or not _source_fence(db, s.pilot, approval)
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
        except (sqlite3.Error, KeyError, TypeError, ProviderError):
            return False

    def _settle(self, action, lease, approval, *, summary=None, recovery=False):
        s = self.session
        svc = service(s.pilot)
        now = s.store.clock()
        with s.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            task = _task(db, s.account_id, action)
            if not task or task["lease"] != lease or task["state"] != "running":
                return "uncertain"
            try:
                proof = svc.journal.status(approval) if svc else None
            except (ProviderError, ValueError, TypeError, sqlite3.Error, OSError):
                proof = None
            if (
                summary is not None
                and _valid_summary(summary)
                and _approved_current(db, task, approval, now, recovery=True)
                and _source_fence(db, s.pilot, approval)
            ):
                state, status, error = "verified", summary["outcome"], None
            elif (
                recovery
                or task["stage"] == "issuing"
                and not (proof and proof["state"] in {"rejected", "not-dispatched"})
            ):
                state, status, error = "uncertain", "uncertain", "tasks-reschedule-outcome-unconfirmed"
                summary = None
            else:
                state, status, error = (
                    "failed",
                    "failed",
                    (
                        "tasks-reschedule-condition-rejected"
                        if proof and proof["state"] == "rejected"
                        else "tasks-reschedule-not-dispatched"
                    ),
                )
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
                    encode({"source": "studio-reschedule", "outcome": status}),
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
        due,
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
            or (offer.action, offer.digest, offer.scope, offer.generation)
            != (action, digest, scope, generation)
            or (offer.preview.review_id, offer.preview.digest, offer.preview.new_due_date)
            != (token, review_digest, due)
            or not self.current(scope, generation, authorized)
        ):
            return "unavailable", None
        try:
            grant = svc.grant(s.pilot, s.account_id)
            if not grant:
                return "unavailable", None
            correction = identity(s.account_id, "action", "studio-reschedule:" + token)
            approval = p.approve(
                grant,
                correction,
                offer.preview,
                review_digest=review_digest,
                owner_confirmed=True,
                now=s.store.clock(),
            )
            reserved = self._reserve(approval, offer, authorized)
            if not reserved:
                return "changed", None
        except (ProviderError, ValueError, TypeError, KeyError, sqlite3.Error, OSError):
            return "unavailable", None
        correction, lease = reserved
        work_authorized = authorized if work_authorized is None else work_authorized
        summary = None
        try:
            connector = svc.connector(s.pilot, grant)
            try:

                def current():
                    return self._dispatch_current(
                        correction, lease, approval, scope, generation, work_authorized
                    )

                evidence = connector.execute(
                    _OPERATION,
                    approval.args,
                    correction,
                    current,
                    approval=approval,
                    before_patch=lambda: self._dispatch_current(
                        correction, lease, approval, scope, generation, work_authorized, issuing=True
                    ),
                )
                if current() and p.receipt_matches(
                    grant, approval, evidence, svc.journal, now=s.store.clock()
                ):
                    summary = _summary(evidence)
            finally:
                connector.close()
        except (ProviderError, ValueError, TypeError, KeyError, sqlite3.Error, OSError):
            pass
        return self._settle(correction, lease, approval, summary=summary), correction

    def recovery_offer(self, action, digest, scope, generation, authorized):
        self.recovery = None
        s = self.session
        svc = service(s.pilot)
        if not svc or not self.current(scope, generation, authorized):
            return None
        try:
            approval = svc.journal.recover(s.account_id, action)
            with s.store.read_db() as db:
                task = _task(db, s.account_id, action)
                if (
                    not task
                    or task["action_digest"] != digest
                    or task["state"] != "uncertain"
                    or task["stage"] != "issuing"
                    or not _approved_current(db, task, approval, s.store.clock(), recovery=True)
                ):
                    return None
            grant = svc.grant(s.pilot, s.account_id)
            if not grant or not _source_task(s, approval.args["source_operation_id"]):
                return None
            token = secrets.token_hex(16)
            self.recovery = (action, digest, scope, generation, token, time.monotonic() + 60)
            return token
        except (ProviderError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, OSError):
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
            approval = svc.journal.recover(s.account_id, action)
            grant = svc.grant(s.pilot, s.account_id)
            if not grant or not _source_task(s, approval.args["source_operation_id"]):
                return "unavailable", None
            lease = secrets.token_hex(16)
            now = s.store.clock()
            with s.lock, s.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                task = _task(db, s.account_id, action)
                if (
                    not task
                    or task["action_digest"] != digest
                    or task["state"] != "uncertain"
                    or task["stage"] != "issuing"
                    or not _normal(s, db, scope, generation)
                    or not _approved_current(db, task, approval, now, recovery=True)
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
                        "studio-reschedule-reconcile-reviewed",
                        encode({"digest": digest}),
                        now,
                    ),
                )
        except (ProviderError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, OSError):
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
        except (ProviderError, ValueError, TypeError, KeyError, sqlite3.Error, OSError):
            pass
        return self._settle(action, lease, approval, summary=summary, recovery=True), action


def detail(session, action, scope, *, recover=True):
    """Activity view for independent correction and admitted historical creation."""
    svc = service(session.pilot)
    if not svc:
        return None
    try:
        if recover:
            settle_abandoned(session.store, session.account_id)
        with session.lock, session.store.read_db() as db:
            if not _normal(session, db, scope, session.generation):
                return None
            task = _task(db, session.account_id, action)
        if not task:
            return None
        args = task["args"]
        operation = args.get("name")
        if operation == "tasks.task.create":
            selected = _source_task(session, action)
            if not selected:
                return None
            source = selected[1]
            result = task["result"]
            with session.store.read_db() as db:
                eligible = not _source_pending(db, session.account_id, action)
            out_args = {"title": source.original_title, "due_date": source.original_due_date}
            extra = {"tasks_date_correction": {"mode": "correct"}} if eligible else {}
            receipt = "The VANCE-created task has a verified saved creation receipt."
        elif operation == _OPERATION:
            with session.store.read_db() as db:
                if not _central_record(db, task):
                    return None
            out_args = {}
            result = None
            extra = {}
            receipt = None
            try:
                grant = svc.grant(session.pilot, session.account_id)
                approval = svc.journal.recover(session.account_id, action) if grant else None
                with session.store.read_db() as db:
                    proof_current = bool(
                        grant
                        and _approved_current(db, task, approval, session.store.clock(), recovery=True)
                        and _source_fence(db, session.pilot, approval)
                    )
                if proof_current:
                    out_args = args["arguments"]
                    result = task["result"] if _valid_summary(task["result"]) else None
                    if result:
                        receipt = (
                            "Google Tasks accepted the date change and I verified the new scheduled date."
                            if result["provider_accepted"]
                            else "The selected task has the requested date; I could not verify whether our earlier request caused the change."
                        )
                else:
                    extra = {"correction_evidence_unavailable": True}
            except (ProviderError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, OSError):
                extra = {"correction_evidence_unavailable": True}
        else:
            return None
        return {
            "action_id": action,
            "digest": task["action_digest"],
            "scope": scope,
            "operation": operation,
            "arguments": out_args,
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
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, OSError):
        return None


def activities(session, scope):
    """Bounded current normal-owner Activity rows, not model/history links."""
    if not service(session.pilot):
        return []
    try:
        settle_abandoned(session.store, session.account_id)
        with session.store.read_db() as db:
            if not _normal(session, db, scope, session.generation):
                return []
            rows = db.execute(
                "SELECT id,created,COALESCE((SELECT MAX(a.created) FROM activity a WHERE a.task_id=t.id AND a.account_id=t.account_id),created) AS updated FROM tasks t WHERE account_id=? AND kind='action' AND json_extract(args,'$.name') IN ('tasks.task.create',?) ORDER BY updated DESC LIMIT 12",
                (session.account_id, _OPERATION),
            ).fetchall()
        result = []
        for row in rows:
            value = detail(session, row["id"], scope, recover=False)
            if value:
                result.append(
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
        return result
    except (ProviderError, ValueError, sqlite3.Error, OSError):
        return []
