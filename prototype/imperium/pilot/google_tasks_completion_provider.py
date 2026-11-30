"""One independently reviewed exact ordinary Google task completion, fixture-gated."""

from dataclasses import asdict, dataclass, field
import hmac

from . import google_tasks_provider as read, google_tasks_create_provider as create
from . import google_tasks_reschedule_provider as shared
from .google_tasks_reschedule_journal import TaskRescheduleJournal
from .contracts import Evidence, ProviderError

NAMESPACE = "google-tasks-completion"
PROVIDER = NAMESPACE
COMPLETE = "tasks.task.complete"
SCOPES = shared.SCOPES
SOURCE = "Previously independently verified VANCE-created ordinary Google task; exact status-only conditional completion"
REVIEW_SECONDS = 120
MAX_SECONDS = shared.MAX_SECONDS
TaskSource = shared.TaskSource
source_reference = shared.source_reference
_ERR = shared._ERR


def canonical_arguments(operation, args):
    if operation != COMPLETE or type(args) is not dict or set(args) != {"source_operation_id"}:
        raise ProviderError("invalid-arguments")
    return {"source_operation_id": shared._id(args["source_operation_id"])}


@dataclass(frozen=True, repr=False)
class CompletionGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    tasklist_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def valid_grant(grant, account, subject, list_id, now):
    if (
        type(grant) is not CompletionGrant
        or grant.namespace != NAMESPACE
        or grant.account_id != account
        or grant.subject != subject
        or not read._matches(account, read._ACCOUNT)
        or not read._matches(subject, read._SUBJECT)
        or type(grant.revision) is not int
        or grant.revision <= 0
        or type(grant.account_epoch) is not int
        or grant.account_epoch < 0
        or type(grant.scopes) is not frozenset
        or grant.scopes != SCOPES
        or type(grant.access_token) is not str
        or not 1 <= len(grant.access_token) <= 4096
        or not read._TOKEN.fullmatch(grant.access_token)
        or not create._finite(now)
        or not create._finite(grant.expires_at)
        or not now < grant.expires_at
        or list_id not in read.admitted_ids(grant.tasklist_ids)
    ):
        raise ProviderError("tasks-completion-grant-unavailable")
    return grant


def _open_task(value, source):
    if type(value) is dict and value.get("status") == "completed":
        _completed_task(value, source)
        raise ProviderError("tasks-completion-already-completed")
    return shared._task(value, source, source.original_due_date)


def _completed_task(value, source):
    try:
        if type(value) is not dict or value.get("status") != "completed" or "completed" not in value:
            raise ValueError()
        completed = read._timestamp(value["completed"])
        clone = dict(value)
        clone["status"] = "needsAction"
        clone.pop("completed")
        item = shared._task(clone, source, source.original_due_date)
        return item | {"status": "completed", "completed_at": completed}
    except _ERR:
        raise ProviderError("tasks-completion-readback-mismatch") from None


@dataclass(frozen=True, repr=False)
class CompletionPreview:
    source: TaskSource
    revision: int
    admission_epoch: int
    task_epoch: int
    session_id: str
    review_id: str
    expected_etag: str
    expected_updated_at: str
    created_at: float
    expires_at: float

    @property
    def args(self):
        return {"source_operation_id": self.source.source_operation_id}

    def binding(self):
        return {"namespace": NAMESPACE, "operation": COMPLETE, **asdict(self)}

    @property
    def digest(self):
        return create._digest(self.binding())


def _preview_value(preview, grant, args, now, *, expired=False):
    if (
        type(preview) is not CompletionPreview
        or type(grant) is not CompletionGrant
        or type(preview.source) is not TaskSource
        or preview.args != canonical_arguments(COMPLETE, args)
        or preview.source.account_id != grant.account_id
        or preview.source.subject != grant.subject
        or preview.revision != grant.revision
        or preview.admission_epoch != grant.account_epoch
        or type(preview.task_epoch) is not int
        or preview.task_epoch < 0
        or any(
            type(v) is not str or not shared._ID.fullmatch(v) for v in (preview.session_id, preview.review_id)
        )
        or not create._finite(preview.created_at)
        or not create._finite(preview.expires_at)
        or not preview.created_at < preview.expires_at <= preview.created_at + REVIEW_SECONDS
        or not create._finite(now)
        or now < preview.created_at
        or (not expired and now >= preview.expires_at)
    ):
        raise ProviderError("tasks-completion-review-changed")
    shared._source_value(preview.source, grant.account_id, args["source_operation_id"])
    shared._etag(preview.expected_etag)
    read._timestamp(preview.expected_updated_at)
    valid_grant(grant, preview.source.account_id, preview.source.subject, preview.source.tasklist_id, now)
    return preview


@dataclass(frozen=True, repr=False)
class CompletionApproval:
    operation_id: str
    preview: CompletionPreview
    approved_at: float
    expires_at: float

    @property
    def args(self):
        return self.preview.args

    @property
    def account_id(self):
        return self.preview.source.account_id

    @property
    def session_id(self):
        return self.preview.session_id

    @property
    def review_id(self):
        return self.preview.review_id

    def binding(self):
        return {
            "operation_id": self.operation_id,
            "preview": self.preview.binding(),
            "approved_at": self.approved_at,
            "expires_at": self.expires_at,
        }

    @property
    def digest(self):
        return create._digest(self.binding())


def approve(grant, operation_id, preview, *, review_digest, owner_confirmed, now):
    if (
        owner_confirmed is not True
        or type(preview) is not CompletionPreview
        or not read._matches(review_digest, read._HASH)
        or not hmac.compare_digest(review_digest, preview.digest)
    ):
        raise ProviderError("tasks-completion-exact-review-required")
    shared._id(operation_id)
    _preview_value(preview, grant, preview.args, now)
    return CompletionApproval(
        operation_id, preview, now, min(preview.expires_at, grant.expires_at, now + REVIEW_SECONDS)
    )


def _approval(approval, grant, args, now, *, recovery=False):
    if (
        type(approval) is not CompletionApproval
        or approval.args != canonical_arguments(COMPLETE, args)
        or not shared._ID.fullmatch(approval.operation_id)
        or not create._finite(now)
        or not create._finite(approval.approved_at)
        or not create._finite(approval.expires_at)
        or not approval.preview.created_at
        <= approval.approved_at
        < approval.expires_at
        <= approval.preview.expires_at
        or now < approval.approved_at
        or (not recovery and now >= approval.expires_at)
    ):
        raise ProviderError("tasks-completion-exact-review-required")
    _preview_value(approval.preview, grant, args, now, expired=recovery)
    return approval


class CompletionJournal(TaskRescheduleJournal):
    """Separate encrypted namespace; use the existing proven one-shot state machine."""

    _FILENAME = "google-tasks-completion-operations.sqlite3"

    @staticmethod
    def _keys(approval):
        if type(approval) is not CompletionApproval:
            raise ProviderError("tasks-completion-exact-review-required")
        for value in (approval.operation_id, approval.session_id, approval.review_id):
            shared._id(value)
        return (
            create._digest([approval.account_id, approval.operation_id]),
            create._digest([approval.account_id, approval.session_id, approval.review_id]),
            create._digest(
                [
                    approval.account_id,
                    approval.preview.source.subject,
                    approval.preview.source.tasklist_id,
                    approval.preview.source.task_id,
                ]
            ),
            approval.digest,
        )

    @staticmethod
    def _binding_approval(raw):
        preview = dict(raw["preview"])
        if preview.pop("namespace") != NAMESPACE or preview.pop("operation") != COMPLETE:
            raise ValueError()
        source = TaskSource(**preview.pop("source"))
        return CompletionApproval(
            raw["operation_id"],
            CompletionPreview(source=source, **preview),
            raw["approved_at"],
            raw["expires_at"],
        )


class GoogleTasksCompletionConnector(shared.GoogleTasksRescheduleConnector):
    """Reuse exact identity/list/task HTTP transport, with completion-only contract."""

    def _checkpoint(
        self, args, authorized, deadline, *, source=None, grant=None, approval=None, recovery=False
    ):
        self._remaining(deadline)

        def permitted():
            try:
                return not self._closed and authorized() is True
            except Exception:
                return False

        if not permitted():
            raise ProviderError("permission-revoked")
        current_source = shared._source_value(
            self._source(self.account_id, args["source_operation_id"]),
            self.account_id,
            args["source_operation_id"],
        )
        current_grant = valid_grant(
            self._load(self.account_id),
            self.account_id,
            self.subject,
            current_source.tasklist_id,
            self._clock(),
        )
        if (
            current_source.subject != current_grant.subject
            or current_grant.revision != self.revision
            or current_grant.account_epoch != self.account_epoch
            or (source is not None and source != current_source)
            or (grant is not None and grant != current_grant)
        ):
            raise ProviderError("tasks-completion-grant-or-source-changed")
        if approval is not None:
            _approval(approval, current_grant, args, self._clock(), recovery=recovery)
            if approval.preview.source != current_source:
                raise ProviderError("tasks-completion-source-changed")
        if not permitted():
            raise ProviderError("permission-revoked")
        self._remaining(deadline)
        return current_source, current_grant

    def _patch_spec(self, args, approval, recovery):
        if (
            type(approval) is not CompletionApproval
            or recovery
            or approval.args != canonical_arguments(COMPLETE, args)
        ):
            raise ProviderError("tasks-completion-unsupported-request")
        return shared._etag(approval.preview.expected_etag), {"status": "completed"}

    def preview(self, args, authorized, *, task_epoch, session_id, review_id, read_only_reviewed):
        selected = canonical_arguments(COMPLETE, args)
        if read_only_reviewed is not True or type(task_epoch) is not int or task_epoch < 0:
            raise ProviderError("tasks-completion-preview-review-required")
        shared._id(session_id)
        shared._id(review_id)
        deadline = self._mono() + MAX_SECONDS
        source, grant = self._checkpoint(selected, authorized, deadline)
        self._identity_list(selected, source, grant, authorized, deadline)
        before = _open_task(self._request("task", selected, source, grant, authorized, deadline), source)
        self._identity_list(selected, source, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, source=source, grant=grant)
        now = self._clock()
        return _preview_value(
            CompletionPreview(
                source,
                grant.revision,
                grant.account_epoch,
                task_epoch,
                session_id,
                review_id,
                before["etag"],
                before["updated_at"],
                now,
                min(now + REVIEW_SECONDS, grant.expires_at),
            ),
            grant,
            selected,
            now,
        )

    def _completed_read(self, args, source, grant, authorized, deadline, approval, *, recovery=False):
        self._identity_list(args, source, grant, authorized, deadline, approval=approval, recovery=recovery)
        item = _completed_task(
            self._request(
                "task", args, source, grant, authorized, deadline, approval=approval, recovery=recovery
            ),
            source,
        )
        self._identity_list(args, source, grant, authorized, deadline, approval=approval, recovery=recovery)
        self._checkpoint(
            args, authorized, deadline, source=source, grant=grant, approval=approval, recovery=recovery
        )
        return item

    def _completion_prove(self, approval, source, grant, item, state):
        self._changed_revision(item, approval)
        accepted = state["accepted_etag"] is not None
        if accepted and (state["accepted_etag"], state["accepted_updated_at"]) != (
            item["etag"],
            item["updated_at"],
        ):
            raise ProviderError("tasks-completion-accepted-version-changed")
        if state["state"] in ("verified", "observed") and (
            state["observed_etag"],
            state["observed_updated_at"],
        ) != (item["etag"], item["updated_at"]):
            raise ProviderError("tasks-completion-verified-version-changed")
        now = read._utc(self._clock())
        outcome = "verified" if accepted else "observed"
        evidence = Evidence(
            PROVIDER,
            COMPLETE,
            source.task_id,
            now,
            {
                "source": SOURCE,
                "source_operation_id": source.source_operation_id,
                "tasklist_id": source.tasklist_id,
                "status": "completed",
                "completed_at": item["completed_at"],
                "etag": item["etag"],
                "updated_at": item["updated_at"],
                "provider_accepted": accepted,
                "externally_verified": True,
                "outcome": outcome,
                "account_id": grant.account_id,
                "google_subject": grant.subject,
                "grant_namespace": NAMESPACE,
                "connection_revision": grant.revision,
                "admission_epoch": grant.account_epoch,
                "approval_digest": approval.digest,
            },
        )
        self._journal.verified(
            approval, outcome, item["etag"], item["updated_at"], now, create._digest(evidence.as_dict())
        )
        return evidence

    def execute(self, operation, args, operation_id, authorized, *, approval, before_patch=None):
        selected = canonical_arguments(operation, args)
        if (
            type(approval) is not CompletionApproval
            or approval.operation_id != operation_id
            or not callable(before_patch)
        ):
            raise ProviderError("tasks-completion-exact-review-required")
        deadline = self._mono() + MAX_SECONDS
        source, grant = self._checkpoint(selected, authorized, deadline, approval=approval)
        self._journal.prepare(approval)
        try:
            self._identity_list(selected, source, grant, authorized, deadline, approval=approval)
            before = _open_task(
                self._request("task", selected, source, grant, authorized, deadline, approval=approval),
                source,
            )
            if (before["etag"], before["updated_at"]) != (
                approval.preview.expected_etag,
                approval.preview.expected_updated_at,
            ):
                raise ProviderError("tasks-completion-version-changed")
            self._checkpoint(selected, authorized, deadline, source=source, grant=grant, approval=approval)
        except ProviderError:
            self._journal.not_dispatched(approval)
            raise
        self._journal.issuing(approval)
        try:
            if before_patch() is not True:
                raise ProviderError("permission-revoked")
            self._checkpoint(selected, authorized, deadline, source=source, grant=grant, approval=approval)
        except Exception:
            self._journal.not_dispatched(approval, issuing=True)
            raise ProviderError("permission-revoked") from None
        try:
            accepted = _completed_task(
                self._request("patch", selected, source, grant, authorized, deadline, approval=approval),
                source,
            )
            self._changed_revision(accepted, approval)
            self._journal.accepted(approval, accepted["etag"], accepted["updated_at"])
        except ProviderError as error:
            if error.code == "tasks-reschedule-precondition-failed":
                self._journal.rejected(approval)
                raise
            try:
                self._journal.uncertain(approval)
            except ProviderError:
                pass
            raise ProviderError("tasks-completion-uncertain", uncertain=True) from None
        try:
            item = self._completed_read(selected, source, grant, authorized, deadline, approval)
            if item["completed_at"] != accepted["completed_at"]:
                raise ProviderError("tasks-completion-readback-mismatch")
            evidence = self._completion_prove(approval, source, grant, item, self._journal.status(approval))
            self._checkpoint(selected, authorized, deadline, source=source, grant=grant, approval=approval)
            return evidence
        except ProviderError:
            raise ProviderError("tasks-completion-accepted-unverified", uncertain=True) from None

    def reconcile(self, operation, args, operation_id, authorized, *, approval, read_only_reviewed):
        selected = canonical_arguments(operation, args)
        if (
            read_only_reviewed is not True
            or type(approval) is not CompletionApproval
            or approval.operation_id != operation_id
        ):
            raise ProviderError("tasks-completion-reconciliation-review-required")
        deadline = self._mono() + MAX_SECONDS
        source, grant = self._checkpoint(selected, authorized, deadline, approval=approval, recovery=True)
        state = self._journal.status(approval)
        if not state or state["state"] not in ("issuing", "uncertain", "accepted", "verified", "observed"):
            raise ProviderError("tasks-completion-reconciliation-unavailable")
        try:
            item = self._completed_read(
                selected, source, grant, authorized, deadline, approval, recovery=True
            )
            evidence = self._completion_prove(approval, source, grant, item, state)
            self._checkpoint(
                selected, authorized, deadline, source=source, grant=grant, approval=approval, recovery=True
            )
            return evidence
        except ProviderError:
            raise ProviderError("tasks-completion-uncertain", uncertain=True) from None


def receipt_matches(grant, approval, evidence, journal, *, now):
    try:
        _approval(approval, grant, approval.args, now, recovery=True)
        state = journal.status(approval)
        d = evidence.data
        expected = approval.preview.source
        return (
            isinstance(evidence, Evidence)
            and evidence.verified is True
            and evidence.provider == PROVIDER
            and evidence.operation == COMPLETE
            and evidence.external_id == expected.task_id
            and d["tasklist_id"] == expected.tasklist_id
            and d["source_operation_id"] == expected.source_operation_id
            and d["account_id"] == grant.account_id
            and d["google_subject"] == grant.subject
            and d["grant_namespace"] == NAMESPACE
            and d["connection_revision"] == grant.revision
            and d["admission_epoch"] == grant.account_epoch
            and d["approval_digest"] == approval.digest
            and d["status"] == "completed"
            and d["externally_verified"] is True
            and d["outcome"] in {"verified", "observed"}
            and d["provider_accepted"] is (d["outcome"] == "verified")
            and state["state"] == d["outcome"]
            and (d["etag"], d["updated_at"]) == (state["observed_etag"], state["observed_updated_at"])
            and read._timestamp(d["completed_at"]) == d["completed_at"]
            and evidence.retrieved_at == state["last_verified_at"]
            and create._digest(evidence.as_dict()) == state["receipt_digest"]
        )
    except _ERR:
        return False
