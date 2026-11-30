"""Reviewed date-only correction of one previously verified VANCE-created task.

Independent write admission. The existing create and readonly grants never
authorize this operation. No completion, delete, move, assignment or search.
"""

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
import hmac
import json
import re
import time
from urllib.parse import quote

import requests

from . import google_tasks_create_provider as create, google_tasks_provider as read
from .contracts import Evidence, ProviderError
from .google import USERINFO_URL, _unique_json_object, _reject_json_constant


NAMESPACE = "google-tasks-reschedule"
PROVIDER = "google-tasks-reschedule"
RESCHEDULE = "tasks.task.reschedule"
SCOPES = create.SCOPES
API = create.API
SOURCE = "Google Tasks exact previously VANCE-created task; date-only conditional correction and independent readback"
MAX_SECONDS = 40.0
MAX_RESPONSE = 65536
REVIEW_SECONDS = 120
_ID = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z", re.ASCII)
_STRONG_ETAG = re.compile(r'"[A-Za-z0-9._~+/=-]{1,250}"\Z', re.ASCII)
_BARE_ETAG = re.compile(r"[A-Za-z0-9._~+/=-]{1,250}\Z", re.ASCII)
_ERR = (ProviderError, ValueError, KeyError, TypeError, AttributeError, OverflowError, UnicodeError)
CAPABILITIES = {
    RESCHEDULE: {
        "description": "Date-only correction of one exact previously verified VANCE-created ordinary task selected from protected Activity. Separate reviewed current ETag; no other fields or mutation.",
        "mutation": True,
        "scopes": sorted(SCOPES),
        "parameters": {
            "type": "object",
            "properties": {
                "source_operation_id": {"type": "string", "pattern": "^[a-f0-9]{32}$", "maxLength": 32},
                "new_due_date": {
                    "type": "string",
                    "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
                    "maxLength": 10,
                },
            },
            "required": ["source_operation_id", "new_due_date"],
            "additionalProperties": False,
        },
    }
}


def _id(value):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError("invalid-arguments")
    return value


def _date(value):
    if type(value) is not str or not _DATE.fullmatch(value):
        raise ProviderError("invalid-arguments")
    try:
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError()
    except ValueError:
        raise ProviderError("invalid-arguments") from None
    return value


def canonical_arguments(operation, args):
    if (
        operation != RESCHEDULE
        or type(args) is not dict
        or set(args) != {"source_operation_id", "new_due_date"}
    ):
        raise ProviderError("invalid-arguments")
    return {
        "source_operation_id": _id(args["source_operation_id"]),
        "new_due_date": _date(args["new_due_date"]),
    }


def canonical_body(args):
    return {"due": canonical_arguments(RESCHEDULE, args)["new_due_date"] + "T00:00:00.000Z"}


def _etag(value):
    # Preserve exact returned value in the review; quote bare opaque tokens
    # as a strong HTTP entity-tag per official Tasks performance guidance.
    # Never use weak ETags, wildcard, whitespace, header-list or arbitrary text.
    if type(value) is str and _STRONG_ETAG.fullmatch(value):
        return value
    if type(value) is str and _BARE_ETAG.fullmatch(value):
        return '"' + value + '"'
    raise ProviderError("tasks-reschedule-etag-unverified")


@dataclass(frozen=True, repr=False)
class GoogleTasksRescheduleGrant:
    namespace: str
    account_id: str
    subject: str
    revision: int
    account_epoch: int
    scopes: frozenset[str]
    tasklist_ids: tuple[str, ...]
    access_token: str = field(repr=False)
    expires_at: float = 0.0


def _grant(grant, account, subject, list_id, now):
    if (
        type(grant) is not GoogleTasksRescheduleGrant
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
        raise ProviderError("tasks-reschedule-grant-unavailable")
    return grant


@dataclass(frozen=True, repr=False)
class TaskSource:
    account_id: str
    subject: str
    source_operation_id: str
    create_approval_digest: str
    create_receipt_digest: str
    create_verified_at: str
    create_revision: int
    create_admission_epoch: int
    create_task_epoch: int
    tasklist_id: str
    task_id: str
    original_title: str
    original_due_date: str | None


def _source_value(source, account, operation):
    if (
        type(source) is not TaskSource
        or source.account_id != account
        or source.source_operation_id != _id(operation)
        or not read._matches(source.account_id, read._ACCOUNT)
        or not read._matches(source.subject, read._SUBJECT)
        or not read._matches(source.create_approval_digest, read._HASH)
        or not read._matches(source.create_receipt_digest, read._HASH)
        or type(source.create_revision) is not int
        or source.create_revision <= 0
        or any(type(v) is not int or v < 0 for v in (source.create_admission_epoch, source.create_task_epoch))
    ):
        raise ProviderError("tasks-reschedule-source-unavailable")
    read._timestamp(source.create_verified_at)
    read.tasklist_id(source.tasklist_id)
    read.tasklist_id(source.task_id)
    read._literal(source.original_title, create.MAX_TITLE)
    if source.original_due_date is not None:
        _date(source.original_due_date)
    return source


def source_reference(create_journal, account_id, source_operation_id, *, central_current):
    """Read actual protected create receipt identity; central authority is separate.

    `central_current(approval,state)` must positively verify the current exact
    owner's verified central create action, source/digest/revision/session/epoch
    and receipt association (not just a claimed operation ID). No ETag was
    retained by create; the fresh preview below obtains it from the task.
    """
    try:
        original = create_journal.recover(account_id, _id(source_operation_id))
        if type(original) is not create.TaskCreateApproval:
            raise ValueError()
        state = create_journal.status(original)
        if not state or state["state"] != "verified" or central_current(original, state) is not True:
            raise ValueError()
        source = TaskSource(
            account_id,
            original.subject,
            source_operation_id,
            original.digest,
            state["receipt_digest"],
            state["last_verified_at"],
            original.revision,
            original.admission_epoch,
            original.task_epoch,
            original.tasklist_id,
            state["task_id"],
            original.title,
            original.due_date,
        )
        _source_value(source, account_id, source_operation_id)
        if create_journal.status(original) != state or central_current(original, state) is not True:
            raise ValueError()
        return source
    except _ERR:
        raise ProviderError("tasks-reschedule-source-unavailable") from None


def _task(value, source, due):
    try:
        item = create._verify_task(value, source.task_id, {"title": source.original_title, "due_date": due})
        _etag(item["etag"])
        # A date-only field must have the provider's UTC midnight semantics;
        # never reinterpret an offset as a different civil due day.
        if due is not None:
            stamp = datetime.fromisoformat(value["due"].replace("Z", "+00:00"))
            if (
                stamp.utcoffset() != timezone.utc.utcoffset(stamp)
                or stamp.date().isoformat() != due
                or any((stamp.hour, stamp.minute, stamp.second, stamp.microsecond))
            ):
                raise ValueError()
        return item
    except _ERR:
        raise ProviderError("tasks-reschedule-task-changed") from None


@dataclass(frozen=True, repr=False)
class ReschedulePreview:
    source: TaskSource
    revision: int
    admission_epoch: int
    task_epoch: int
    session_id: str
    review_id: str
    expected_etag: str
    expected_updated_at: str
    new_due_date: str
    created_at: float
    expires_at: float

    @property
    def args(self):
        return {"source_operation_id": self.source.source_operation_id, "new_due_date": self.new_due_date}

    def binding(self):
        return {"namespace": NAMESPACE, "operation": RESCHEDULE, **asdict(self)}

    @property
    def digest(self):
        return create._digest(self.binding())


def _preview_value(preview, grant, args, now, *, expired=False):
    if (
        type(preview) is not ReschedulePreview
        or type(grant) is not GoogleTasksRescheduleGrant
        or type(preview.source) is not TaskSource
        or preview.args != canonical_arguments(RESCHEDULE, args)
        or preview.source.account_id != grant.account_id
        or preview.source.subject != grant.subject
        or type(preview.revision) is not int
        or preview.revision != grant.revision
        or type(preview.admission_epoch) is not int
        or preview.admission_epoch != grant.account_epoch
        or type(preview.task_epoch) is not int
        or preview.task_epoch < 0
        or any(type(v) is not str or not _ID.fullmatch(v) for v in (preview.session_id, preview.review_id))
        or preview.new_due_date == preview.source.original_due_date
        or not create._finite(preview.created_at)
        or not create._finite(preview.expires_at)
        or not preview.created_at < preview.expires_at <= preview.created_at + REVIEW_SECONDS
        or not create._finite(now)
        or now < preview.created_at
        or not expired
        and now >= preview.expires_at
    ):
        raise ProviderError("tasks-reschedule-review-changed")
    _source_value(preview.source, grant.account_id, args["source_operation_id"])
    _etag(preview.expected_etag)
    read._timestamp(preview.expected_updated_at)
    _grant(grant, preview.source.account_id, preview.source.subject, preview.source.tasklist_id, now)
    return preview


@dataclass(frozen=True, repr=False)
class TaskRescheduleApproval:
    operation_id: str
    preview: ReschedulePreview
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
        or type(preview) is not ReschedulePreview
        or not read._matches(review_digest, read._HASH)
        or not hmac.compare_digest(review_digest, preview.digest)
    ):
        raise ProviderError("tasks-reschedule-exact-review-required")
    _id(operation_id)
    _preview_value(preview, grant, preview.args, now)
    return TaskRescheduleApproval(
        operation_id, preview, now, min(preview.expires_at, grant.expires_at, now + REVIEW_SECONDS)
    )


def _approval_value(approval, grant, args, operation_id, now, *, recovery=False):
    if (
        type(approval) is not TaskRescheduleApproval
        or type(approval.preview) is not ReschedulePreview
        or not create._finite(now)
        or approval.operation_id != _id(operation_id)
        or approval.args != canonical_arguments(RESCHEDULE, args)
        or not create._finite(approval.approved_at)
        or not create._finite(approval.expires_at)
        or not approval.preview.created_at
        <= approval.approved_at
        < approval.expires_at
        <= approval.preview.expires_at
        or now < approval.approved_at
        or not recovery
        and now >= approval.expires_at
    ):
        raise ProviderError("tasks-reschedule-exact-review-required")
    _preview_value(approval.preview, grant, args, now, expired=recovery)
    return approval


class GoogleTasksRescheduleConnector:
    """Explicit read preview, single conditional PATCH, known-target GET recovery."""

    def __init__(
        self,
        account_id,
        subject,
        revision,
        account_epoch,
        load_grant,
        load_source,
        journal,
        *,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        self.account_id, self.subject, self.revision, self.account_epoch = (
            account_id,
            subject,
            revision,
            account_epoch,
        )
        self._load, self._source, self._journal = load_grant, load_source, journal
        self._clock, self._mono = clock, monotonic
        self._closed = False

    def close(self):
        self._closed = True

    def _remaining(self, deadline):
        remaining = deadline - self._mono()
        if not create._finite(remaining) or not 0 < remaining <= MAX_SECONDS:
            raise ProviderError("tasks-reschedule-deadline")
        return remaining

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
        try:
            current_source = _source_value(
                self._source(self.account_id, args["source_operation_id"]),
                self.account_id,
                args["source_operation_id"],
            )
            current_grant = _grant(
                self._load(self.account_id),
                self.account_id,
                self.subject,
                current_source.tasklist_id,
                self._clock(),
            )
        except ProviderError:
            raise
        except Exception:
            raise ProviderError("tasks-reschedule-grant-or-source-unavailable") from None
        if (
            current_source.subject != current_grant.subject
            or current_grant.revision != self.revision
            or current_grant.account_epoch != self.account_epoch
            or source is not None
            and source != current_source
            or grant is not None
            and grant != current_grant
        ):
            raise ProviderError("tasks-reschedule-grant-or-source-changed")
        if approval is not None:
            _approval_value(
                approval, current_grant, args, approval.operation_id, self._clock(), recovery=recovery
            )
            if approval.preview.source != current_source:
                raise ProviderError("tasks-reschedule-source-changed")
        if not permitted():
            raise ProviderError("permission-revoked")
        self._remaining(deadline)
        return current_source, current_grant

    def _patch_spec(self, args, approval, recovery):
        if type(approval) is not TaskRescheduleApproval or recovery:
            raise ProviderError("tasks-reschedule-unsupported-request")
        return _etag(approval.preview.expected_etag), canonical_body(args)

    def _request(self, kind, args, source, grant, authorized, deadline, *, approval=None, recovery=False):
        self._checkpoint(
            args, authorized, deadline, source=source, grant=grant, approval=approval, recovery=recovery
        )
        list_id = quote(read.tasklist_id(source.tasklist_id), safe="")
        task_id = quote(read.tasklist_id(source.task_id), safe="")
        task_url = API + "/lists/" + list_id + "/tasks/" + task_id
        method = "GET"
        params = {"fields": create._FIELDS}
        kwargs = {}
        headers = {
            "Authorization": "Bearer " + grant.access_token,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
        if kind == "identity":
            url, params = USERINFO_URL, {}
        elif kind == "list":
            url, params = API + "/users/@me/lists/" + list_id, {"fields": read.METADATA_FIELDS}
        elif kind == "task":
            url = task_url
        elif kind == "patch":
            etag, body = self._patch_spec(args, approval, recovery)
            url, method = task_url, "PATCH"
            headers["If-Match"] = etag
            kwargs = {"json": body}
        else:
            raise ProviderError("tasks-reschedule-unsupported-request")
        response = None
        try:
            with requests.Session() as session:
                session.trust_env = False
                session.auth = None
                session.proxies.clear()
                session.cert = None
                session.verify = True
                self._checkpoint(
                    args,
                    authorized,
                    deadline,
                    source=source,
                    grant=grant,
                    approval=approval,
                    recovery=recovery,
                )
                remaining = self._remaining(deadline)
                response = session.request(
                    method,
                    url,
                    params=params,
                    headers=headers,
                    timeout=(min(5, remaining), min(12, remaining)),
                    allow_redirects=False,
                    stream=True,
                    **kwargs,
                )
                if method == "PATCH" and response.status_code == 412:
                    raise ProviderError("tasks-reschedule-precondition-failed")
                if type(response.status_code) is not int or response.status_code != 200:
                    raise ProviderError("tasks-reschedule-http-error")
                if response.headers.get("Content-Type", "").split(";", 1)[
                    0
                ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                    None,
                    "identity",
                ):
                    raise ProviderError("tasks-reschedule-response-invalid")
                length = response.headers.get("Content-Length")
                if length is not None and (
                    not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > MAX_RESPONSE
                ):
                    raise ProviderError("tasks-reschedule-response-limit")
                body = bytearray()
                for chunk in response.iter_content(16384):
                    self._remaining(deadline)
                    # Save a genuine matching acceptance if authority changes
                    # after the conditional write crossed provider boundary.
                    if method != "PATCH":
                        self._checkpoint(
                            args,
                            authorized,
                            deadline,
                            source=source,
                            grant=grant,
                            approval=approval,
                            recovery=recovery,
                        )
                    if type(chunk) is not bytes or len(body) + len(chunk) > MAX_RESPONSE:
                        raise ProviderError("tasks-reschedule-response-limit")
                    body.extend(chunk)
                if length is not None and len(body) != int(length):
                    raise ProviderError("tasks-reschedule-response-invalid")
                value = json.loads(
                    body.decode("utf-8"),
                    object_pairs_hook=_unique_json_object,
                    parse_constant=_reject_json_constant,
                )
                if type(value) is not dict:
                    raise ProviderError("tasks-reschedule-response-invalid")
        except requests.RequestException:
            raise ProviderError("tasks-reschedule-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("tasks-reschedule-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        if method != "PATCH":
            self._checkpoint(
                args, authorized, deadline, source=source, grant=grant, approval=approval, recovery=recovery
            )
        return value

    def _identity_list(self, args, source, grant, authorized, deadline, *, approval=None, recovery=False):
        kwargs = {"approval": approval, "recovery": recovery}
        identity = self._request("identity", args, source, grant, authorized, deadline, **kwargs)
        if identity.get("sub") != grant.subject or identity.get("email_verified") is not True:
            raise ProviderError("tasks-reschedule-identity-mismatch")
        read._metadata(
            self._request("list", args, source, grant, authorized, deadline, **kwargs), source.tasklist_id
        )

    def preview(self, args, authorized, *, task_epoch, session_id, review_id, read_only_reviewed):
        selected = canonical_arguments(RESCHEDULE, args)
        if read_only_reviewed is not True or type(task_epoch) is not int or task_epoch < 0:
            raise ProviderError("tasks-reschedule-preview-review-required")
        _id(session_id)
        _id(review_id)
        deadline = self._mono() + MAX_SECONDS
        source, grant = self._checkpoint(selected, authorized, deadline)
        if selected["new_due_date"] == source.original_due_date:
            raise ProviderError("tasks-reschedule-date-unchanged")
        self._identity_list(selected, source, grant, authorized, deadline)
        before = _task(
            self._request("task", selected, source, grant, authorized, deadline),
            source,
            source.original_due_date,
        )
        self._identity_list(selected, source, grant, authorized, deadline)
        self._checkpoint(selected, authorized, deadline, source=source, grant=grant)
        now = self._clock()
        preview = ReschedulePreview(
            source,
            grant.revision,
            grant.account_epoch,
            task_epoch,
            session_id,
            review_id,
            before["etag"],
            before["updated_at"],
            selected["new_due_date"],
            now,
            min(now + REVIEW_SECONDS, grant.expires_at),
        )
        return _preview_value(preview, grant, selected, now)

    def _read_current(
        self, args, source, grant, authorized, deadline, approval, *, recovery=False, already_bracketed=False
    ):
        opts = {"approval": approval, "recovery": recovery}
        if not already_bracketed:
            self._identity_list(args, source, grant, authorized, deadline, **opts)
        after = _task(
            self._request("task", args, source, grant, authorized, deadline, **opts),
            source,
            args["new_due_date"],
        )
        self._identity_list(args, source, grant, authorized, deadline, **opts)
        self._checkpoint(args, authorized, deadline, source=source, grant=grant, **opts)
        return after

    def _changed_revision(self, item, approval):
        if _etag(item["etag"]) == _etag(approval.preview.expected_etag) or datetime.fromisoformat(
            item["updated_at"].replace("Z", "+00:00")
        ) < datetime.fromisoformat(approval.preview.expected_updated_at.replace("Z", "+00:00")):
            raise ProviderError("tasks-reschedule-revision-unverified")

    def _prove(self, approval, source, grant, item, state, *, recovery):
        self._changed_revision(item, approval)
        accepted = state["accepted_etag"] is not None
        if accepted and (state["accepted_etag"], state["accepted_updated_at"]) != (
            item["etag"],
            item["updated_at"],
        ):
            raise ProviderError("tasks-reschedule-accepted-version-changed")
        if state["state"] in ("verified", "observed") and (
            state["observed_etag"],
            state["observed_updated_at"],
        ) != (item["etag"], item["updated_at"]):
            raise ProviderError("tasks-reschedule-verified-version-changed")
        outcome = "verified" if accepted else "observed"
        now = read._utc(self._clock())
        evidence = Evidence(
            PROVIDER,
            RESCHEDULE,
            source.task_id,
            now,
            {
                "source": SOURCE,
                "source_operation_id": source.source_operation_id,
                "tasklist_id": source.tasklist_id,
                "new_due_date": approval.preview.new_due_date,
                "status": "needsAction",
                "observed_etag": item["etag"],
                "observed_updated_at": item["updated_at"],
                "account_id": grant.account_id,
                "google_subject": grant.subject,
                "grant_namespace": NAMESPACE,
                "connection_revision": grant.revision,
                "admission_epoch": grant.account_epoch,
                "task_epoch": approval.preview.task_epoch,
                "approval_digest": approval.digest,
                "operation_id": approval.operation_id,
                "provider_accepted": accepted,
                "externally_verified": True,
                "outcome": outcome,
                "reconciliation": recovery,
            },
        )
        self._journal.verified(
            approval, outcome, item["etag"], item["updated_at"], now, create._digest(evidence.as_dict())
        )
        return evidence

    def execute(self, operation, args, operation_id, authorized, *, approval, before_patch=None):
        selected = canonical_arguments(operation, args)
        if type(approval) is not TaskRescheduleApproval or approval.operation_id != operation_id:
            raise ProviderError("tasks-reschedule-exact-review-required")
        if not callable(before_patch):
            raise ProviderError("tasks-reschedule-central-dispatch-required")
        deadline = self._mono() + MAX_SECONDS
        source, grant = self._checkpoint(selected, authorized, deadline, approval=approval)
        self._journal.prepare(approval)
        try:
            self._identity_list(selected, source, grant, authorized, deadline, approval=approval)
            current = _task(
                self._request("task", selected, source, grant, authorized, deadline, approval=approval),
                source,
                source.original_due_date,
            )
            if (current["etag"], current["updated_at"]) != (
                approval.preview.expected_etag,
                approval.preview.expected_updated_at,
            ):
                raise ProviderError("tasks-reschedule-review-stale")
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
            result = self._request("patch", selected, source, grant, authorized, deadline, approval=approval)
            accepted = _task(result, source, selected["new_due_date"])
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
            raise ProviderError("tasks-reschedule-uncertain", uncertain=True) from None
        try:
            item = self._read_current(
                selected, source, grant, authorized, deadline, approval, already_bracketed=True
            )
            evidence = self._prove(
                approval, source, grant, item, self._journal.status(approval), recovery=False
            )
            self._checkpoint(selected, authorized, deadline, source=source, grant=grant, approval=approval)
            return evidence
        except ProviderError:
            raise ProviderError("tasks-reschedule-accepted-unverified", uncertain=True) from None

    def reconcile(self, operation, args, operation_id, authorized, *, approval, read_only_reviewed):
        selected = canonical_arguments(operation, args)
        if (
            read_only_reviewed is not True
            or type(approval) is not TaskRescheduleApproval
            or approval.operation_id != operation_id
        ):
            raise ProviderError("tasks-reschedule-reconciliation-review-required")
        deadline = self._mono() + MAX_SECONDS
        source, grant = self._checkpoint(selected, authorized, deadline, approval=approval, recovery=True)
        state = self._journal.status(approval)
        if state is None or state["state"] not in (
            "issuing",
            "uncertain",
            "accepted",
            "verified",
            "observed",
        ):
            raise ProviderError("tasks-reschedule-reconciliation-unavailable")
        try:
            item = self._read_current(selected, source, grant, authorized, deadline, approval, recovery=True)
            evidence = self._prove(approval, source, grant, item, state, recovery=True)
            self._checkpoint(
                selected, authorized, deadline, source=source, grant=grant, approval=approval, recovery=True
            )
            return evidence
        except ProviderError:
            raise ProviderError("tasks-reschedule-uncertain", uncertain=True) from None


def receipt_matches(grant, approval, evidence, journal, *, now=None):
    try:
        if type(approval) is not TaskRescheduleApproval:
            raise ValueError()
        now = time.time() if now is None else now
        _approval_value(approval, grant, approval.args, approval.operation_id, now, recovery=True)
        if type(evidence) is dict:
            if set(evidence) != {"provider", "operation", "external_id", "retrieved_at", "data", "verified"}:
                raise ValueError()
            evidence = Evidence(**evidence)
        source = approval.preview.source
        if (
            type(evidence) is not Evidence
            or evidence.provider != PROVIDER
            or evidence.operation != RESCHEDULE
            or evidence.external_id != source.task_id
            or evidence.verified is not True
        ):
            raise ValueError()
        read._timestamp(evidence.retrieved_at)
        state = journal.status(approval)
        data = evidence.data
        expected = {
            "source": SOURCE,
            "source_operation_id": source.source_operation_id,
            "tasklist_id": source.tasklist_id,
            "new_due_date": approval.preview.new_due_date,
            "status": "needsAction",
            "account_id": grant.account_id,
            "google_subject": grant.subject,
            "grant_namespace": NAMESPACE,
            "connection_revision": grant.revision,
            "admission_epoch": grant.account_epoch,
            "task_epoch": approval.preview.task_epoch,
            "approval_digest": approval.digest,
            "operation_id": approval.operation_id,
            "externally_verified": True,
        }
        if (
            not state
            or state["state"] not in ("verified", "observed")
            or state["receipt_digest"] != create._digest(evidence.as_dict())
            or state["last_verified_at"] != evidence.retrieved_at
            or type(data) is not dict
            or set(data)
            != set(expected)
            | {"observed_etag", "observed_updated_at", "provider_accepted", "outcome", "reconciliation"}
            or any(type(data[k]) is not type(v) or data[k] != v for k, v in expected.items())
            or data["outcome"] != state["state"]
            or data["provider_accepted"] is not (state["state"] == "verified")
            or type(data["reconciliation"]) is not bool
            or data["outcome"] == "observed"
            and data["reconciliation"] is not True
            or (data["observed_etag"], data["observed_updated_at"])
            != (state["observed_etag"], state["observed_updated_at"])
        ):
            raise ValueError()
        _etag(data["observed_etag"])
        read._timestamp(data["observed_updated_at"])
        return True
    except _ERR:
        return False


def render_reschedule_receipt(grant, approval, evidence, journal, *, now=None):
    if not receipt_matches(grant, approval, evidence, journal, now=now):
        return None
    data = evidence.data if type(evidence) is Evidence else evidence["data"]
    day = approval.preview.new_due_date
    if data["provider_accepted"] is True:
        return f"Google Tasks accepted the date change, and I verified the task is scheduled for {day}."
    return f"I verified the task is currently scheduled for {day}. I couldn't verify whether my earlier request caused that change."
