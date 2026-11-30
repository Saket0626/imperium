"""Fixture-only owner-local independent Google Tasks completion admission.

No operator flow invokes consent. Provider conditional-write semantics and
authoritative central host admission must be verified before live setup.
Fixtures may inject a positive host gate and disposable HTTP transport.
"""

from dataclasses import dataclass, field
import math
import os
from pathlib import Path
import re
import time

from .contracts import ProviderError
from .google import _EMAIL
from .google_tasks_completion_connection import GoogleTasksCompletionConnectionStore
from .google_tasks_completion_provider import COMPLETE, NAMESPACE, SCOPES, CompletionGrant
from .google_tasks_provider import _ACCOUNT, _SUBJECT, _TOKEN, admitted_ids
from .google_tasks_setup import ListMetadata, REVIEW_SECONDS, VERIFY_SECONDS, _SetupHttp, _owner_epoch
from .google_sheets_oauth import TokenCandidate, load_client, _CLIENT_ID
from .google_tasks_create_setup import _key_material, _worker_lock, _ready

PROFILE = "tasks-completion"
CONFIG = "google_tasks_completion"
KEY_PATTERN = r"VANCE_GOOGLE_TASKS_COMPLETION_[A-Z0-9_]*ENCRYPTION_KEY"
SCOPE_DISCLOSURE = "Google Tasks permission can create, edit, organize and delete all tasks. VANCE permits only separately reviewed status-only completions of previously verified VANCE-created tasks in exact selected lists. This setup changes no task."


def _fault(code):
    return ProviderError("tasks-completion-setup-" + code)


@dataclass(frozen=True)
class CompletionSetupProfile:
    client_file: Path = field(repr=False)
    client_id: str
    key_ref: str


@dataclass(frozen=True)
class CompletionAdmissionFence:
    """Independent central write-admission mirror, NOT a ReadProvider row.

    Trusted host's current owner global epoch and completion namespace epoch,
    revision and event. A namespace must already be initialized by real
    write admission policy. Missing/unknown snapshots are never inferred.
    """

    owner_epoch: int
    admission_epoch: int
    revision: int
    event: str | None

    def __post_init__(self):
        if (
            any(
                type(value) is not int or not 0 <= value < 2**63 - 1
                for value in (self.owner_epoch, self.admission_epoch, self.revision)
            )
            or (self.revision == 0 and self.event is not None)
            or (self.revision > 0 and self.event not in ("connected", "revoked"))
        ):
            raise _fault("fence-invalid")


@dataclass(frozen=True)
class InitialReview:
    account_id: str
    expected_email: str = field(repr=False)
    tasklist_ids: tuple[str, ...] = field(repr=False)
    expected_subject: str | None = field(repr=False)
    replaces_existing: bool
    operations: tuple[str, ...] = (COMPLETE,)
    scopes: tuple[str, ...] = tuple(sorted(SCOPES))
    provider_scope_disclosure: str = SCOPE_DISCLOSURE
    grants_only_completion_locally: bool = True
    setup_changes_any_task: bool = False


@dataclass(frozen=True)
class FinalReview:
    account_id: str
    verified_email: str = field(repr=False)
    verified_subject: str = field(repr=False)
    lists: tuple[ListMetadata, ...] = field(repr=False)
    expires_at: float
    replaces_existing: bool
    operations: tuple[str, ...] = (COMPLETE,)
    scopes: tuple[str, ...] = tuple(sorted(SCOPES))
    provider_scope_disclosure: str = SCOPE_DISCLOSURE
    grants_only_completion_locally: bool = True
    setup_changes_any_task: bool = False

    @property
    def tasklist_ids(self):
        return tuple(row.tasklist_id for row in self.lists)


def validate_profile(config, config_path, *, checkout_root):
    """Closed nonsecret profile; never open own or peer credential file here."""
    try:
        own = config[CONFIG]
        if (
            type(config) is not dict
            or type(own) is not dict
            or set(own) != {"enabled", "operations", "client_id", "client_secrets_file", "encryption_key_env"}
            or own["enabled"] is not True
            or type(own["operations"]) is not list
            or own["operations"] != [COMPLETE]
        ):
            raise ValueError()
        ref, client_id, raw = own["encryption_key_env"], own["client_id"], own["client_secrets_file"]
        if (
            type(ref) is not str
            or len(ref) > 102
            or not re.fullmatch(KEY_PATTERN, ref)
            or type(client_id) is not str
            or not _CLIENT_ID.fullmatch(client_id)
            or type(raw) is not str
            or not Path(raw).is_absolute()
            or Path(raw).is_symlink()
        ):
            raise ValueError()
        client = Path(raw).resolve()
        config_dir = Path(config_path).resolve().parent
        state = (config_dir / Path(config["state_directory"])).resolve()
        repo = Path(checkout_root).resolve()
        if client.is_relative_to(state) or client.is_relative_to(repo):
            raise ValueError()
        own_value = os.environ.get(ref)
        own_material = _key_material(own_value)
        for name, peer in config.items():
            if name == CONFIG or type(peer) is not dict:
                continue
            other_ref = peer.get("encryption_key_env")
            if type(other_ref) is str and (
                other_ref.upper().startswith("VANCE_GOOGLE_TASKS_COMPLETION_")
                or other_ref.casefold() == ref.casefold()
                or own_value
                and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", other_ref)
                and (
                    os.environ.get(other_ref) == own_value
                    or own_material is not None
                    and _key_material(os.environ.get(other_ref)) == own_material
                )
            ):
                raise ValueError()
            if peer.get("client_id") == client_id:
                raise ValueError()
            other = peer.get("client_secrets_file")
            if type(other) is str and (config_dir / Path(other)).resolve() == client:
                raise ValueError()
        return CompletionSetupProfile(client, client_id, ref)
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise _fault("profile-unavailable") from None


def acquire_desktop_candidate(
    profile,
    review,
    *,
    completion_host_ready,
    consent,
    token_exchange,
    clock=time.time,
    monotonic=time.monotonic,
    session=None,
):
    """Trusted host-only exact online PKCE profile; fixture seam, no live CLI."""
    if (
        type(profile) is not CompletionSetupProfile
        or type(review) is not InitialReview
        or not callable(consent)
        or not callable(token_exchange)
        or not _ready(completion_host_ready)
        or review.operations != (COMPLETE,)
        or review.scopes != tuple(sorted(SCOPES))
        or review.provider_scope_disclosure != SCOPE_DISCLOSURE
        or review.grants_only_completion_locally is not True
        or review.setup_changes_any_task is not False
    ):
        raise _fault("write-host-required")
    desktop = load_client(profile.client_file, profile=PROFILE)
    if desktop.client_id != profile.client_id:
        raise _fault("client-identity-mismatch")
    if not _ready(completion_host_ready):
        raise _fault("write-host-required")
    proof = consent(desktop, review.expected_email, profile=PROFILE, monotonic=monotonic)
    if not _ready(completion_host_ready):
        raise _fault("write-host-required")
    candidate = token_exchange(
        desktop, proof, session=session, clock=clock, monotonic=monotonic, profile=PROFILE
    )
    if not _ready(completion_host_ready):
        raise _fault("write-host-required")
    return candidate


def _snapshot(store, account_id, current_fence):
    try:
        value = current_fence(account_id)
        if (
            type(value) is not CompletionAdmissionFence
            or _owner_epoch(store, account_id) != value.owner_epoch
        ):
            raise ValueError()
        return value
    except Exception:
        raise _fault("fence-unavailable") from None


def setup_owner_tasks_completion(
    store,
    manager,
    account_id,
    tasklist_ids,
    expected_email,
    *,
    current_fence,
    completion_host_ready,
    confirm_initial,
    acquire_candidate,
    confirm_admission,
    expected_subject=None,
    replace_existing=False,
    session=None,
    monotonic=time.monotonic,
    _held_lock=None,
    _expected_fence=None,
):
    """Exact confirmed owner/list admission with independent central write fence.

    current_fence(account_id) -> CompletionAdmissionFence or None. Host callback
    passed to manager.on_change must CAS the namespace revision/admission epoch
    and owner epoch against that same authoritative central mirror atomically.
    No ReadProvider registration or namespace inference is performed here. This is fixture-only.
    """
    if not _ready(completion_host_ready):
        raise _fault("write-host-required")
    if (
        type(manager) is not GoogleTasksCompletionConnectionStore
        or manager.namespace != NAMESPACE
        or type(account_id) is not str
        or not _ACCOUNT.fullmatch(account_id)
        or type(expected_email) is not str
        or len(expected_email) > 254
        or not _EMAIL.fullmatch(expected_email)
        or expected_subject is not None
        and (type(expected_subject) is not str or not _SUBJECT.fullmatch(expected_subject))
        or session is None
        or type(replace_existing) is not bool
        or not all(
            callable(cb)
            for cb in (current_fence, confirm_initial, acquire_candidate, confirm_admission, monotonic)
        )
    ):
        raise _fault("arguments-invalid")
    ids = tuple(sorted(admitted_ids(tasklist_ids)))
    state = Path(store.path).resolve().parent
    if Path(
        store.path
    ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "google-tasks-completion" / (
        NAMESPACE + ".sqlite3"
    ):
        raise _fault("store-mismatch")
    lock, owns_lock = _worker_lock(state, _held_lock)
    client = None
    try:

        def snapshot():
            return _snapshot(store, account_id, current_fence)

        original = snapshot()
        if _expected_fence is not None and original != _expected_fence:
            raise _fault("connection-changed")
        revision = manager.revision(account_id)
        status = manager.status(account_id)
        if (
            revision != original.revision
            or status.get("reason")
            not in {"not-connected", "connected", "revoked", "expired", "owner-epoch-changed"}
            or status.get("revision") not in (None, original.revision)
            or original.event is None
            and status.get("reason") != "not-connected"
            or original.event == "revoked"
            and status.get("reason") != "revoked"
            or original.event == "connected"
            and status.get("reason") not in {"connected", "expired", "owner-epoch-changed"}
        ):
            raise _fault("connection-unavailable")
        replacing = original.event == "connected"
        if replacing and not replace_existing:
            raise _fault("explicit-replacement-required")
        previous = manager.load(account_id) if status.get("connected") is True else None
        if status.get("connected") is True and (
            type(previous) is not CompletionGrant
            or previous.revision != original.revision
            or previous.account_epoch != original.admission_epoch
        ):
            raise _fault("connection-unavailable")
        if previous is not None:
            if expected_subject is not None and expected_subject != previous.subject:
                raise _fault("identity-mismatch")
            expected_subject = previous.subject

        def current():
            try:
                return (
                    _ready(completion_host_ready)
                    and snapshot() == original
                    and manager.revision(account_id) == revision
                )
            except Exception:
                return False

        initial = InitialReview(account_id, expected_email, ids, expected_subject, replacing)
        if confirm_initial(initial) is not True:
            raise _fault("cancelled")
        if not current():
            raise _fault("connection-changed")
        candidate = acquire_candidate(initial)
        now = store.clock()
        if (
            type(candidate) is not TokenCandidate
            or type(now) not in (int, float)
            or not math.isfinite(now)
            or type(candidate.scopes) is not frozenset
            or candidate.scopes != SCOPES
            or type(candidate.access_token) is not str
            or not 1 <= len(candidate.access_token) <= 4096
            or not _TOKEN.fullmatch(candidate.access_token)
            or type(candidate.expires_at) not in (int, float)
            or not math.isfinite(candidate.expires_at)
            or not now < candidate.expires_at <= now + 86400
            or not current()
        ):
            raise _fault("token-unavailable")
        # Existing strictly closed metadata-only transport. No task catalog,
        # task read or mutation is reachable in this setup path.
        client = _SetupHttp(
            candidate, expected_email, expected_subject, current, store.clock, monotonic, session
        )
        identity, reviewed = client.verify_lists(ids)
        subject, email = identity
        deadline = monotonic() + REVIEW_SECONDS
        final = FinalReview(account_id, email, subject, reviewed, candidate.expires_at, replacing)
        if confirm_admission(final) is not True:
            raise _fault("cancelled-after-consent")
        client.checkpoint(deadline)
        repeated, rows = client.verify_lists(ids, deadline=min(deadline, monotonic() + VERIFY_SECONDS))
        if repeated != identity or rows != reviewed:
            raise _fault("list-changed")
        client.checkpoint(deadline)
        published = manager.publish(
            account_id,
            expected_revision=revision,
            expected_epoch=original.admission_epoch,
            credentials={
                "subject": subject,
                "scopes": sorted(SCOPES),
                "tasklist_ids": list(ids),
                "access_token": candidate.access_token,
                "expires_at": candidate.expires_at,
            },
        )
        bound = manager.load(account_id)
        latest = snapshot()
        if (
            type(bound) is not CompletionGrant
            or bound.revision != published
            or published != revision + 1
            or bound.subject != subject
            or bound.tasklist_ids != ids
            or bound.scopes != SCOPES
            or bound.account_epoch != latest.admission_epoch
            or latest.event != "connected"
            or latest.revision != published
            or latest.admission_epoch <= original.admission_epoch
            or not _ready(completion_host_ready)
        ):
            raise _fault("publication-unverified")
        return {
            "saved_authorization": True,
            "revision": published,
            "list_count": len(ids),
            "expires_at": bound.expires_at,
            "identity_and_list_metadata_verified": True,
            "completion_action_verified": False,
            "broader_provider_scope_disclosed": True,
        }
    finally:
        if client is not None:
            client.close()
        if owns_lock:
            lock.close()


def revoke_owner_tasks_completion(store, manager, account_id, *, current_fence, confirm, _held_lock=None):
    """Explicit local grant retirement only; no provider call or receipt deletion.

    The manager callback must already be bound to the reviewed owner epoch.
    No pending unapproved publication is completed on behalf of this call.
    """
    if (
        type(manager) is not GoogleTasksCompletionConnectionStore
        or manager.namespace != NAMESPACE
        or type(account_id) is not str
        or not _ACCOUNT.fullmatch(account_id)
        or not callable(confirm)
        or not callable(current_fence)
    ):
        raise _fault("arguments-invalid")
    state = Path(store.path).resolve().parent
    if Path(
        store.path
    ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / NAMESPACE / (
        NAMESPACE + ".sqlite3"
    ):
        raise _fault("store-mismatch")
    lock, owned = _worker_lock(state, _held_lock)
    try:
        prior = _snapshot(store, account_id, current_fence)
        status = manager.status(account_id)
        if (
            prior.event == "revoked"
            and status.get("reason") == "revoked"
            and manager.revision(account_id) == prior.revision
        ):
            return {"locally_revoked": True, "revision": prior.revision, "provider_revoked": False}
        revision_before = manager.revision(account_id)
        reason = status.get("reason")
        ordinary = (
            prior.event == "connected"
            and revision_before == prior.revision
            and status.get("revision") == revision_before
            and reason in {"connected", "expired", "owner-epoch-changed"}
        )
        abandoned = (
            reason in {"pending-connect", "pending-revoke"}
            and status.get("revision") == revision_before
            and revision_before >= prior.revision
            and revision_before > 0
        )
        if not (ordinary or abandoned):
            raise _fault("connection-unavailable")
        if confirm(account_id, revision_before) is not True:
            raise _fault("cancelled")
        if (
            _snapshot(store, account_id, current_fence) != prior
            or manager.revision(account_id) != revision_before
            or manager.status(account_id) != status
        ):
            raise _fault("connection-changed")
        # Explicitly supersede an abandoned encrypted stage with a local
        # revocation tombstone; never recover an unapproved pending-connect.
        revision = manager.revoke(
            account_id, expected_revision=revision_before, expected_epoch=prior.admission_epoch
        )
        latest = _snapshot(store, account_id, current_fence)
        if (
            latest.event != "revoked"
            or latest.revision != revision
            or latest.admission_epoch <= prior.admission_epoch
            or manager.load(account_id) is not None
            or manager.status(account_id).get("reason") != "revoked"
        ):
            raise _fault("revocation-unverified")
        return {"locally_revoked": True, "revision": revision, "provider_revoked": False}
    finally:
        if owned:
            lock.close()


if __name__ == "__main__":
    raise SystemExit("tasks-completion-live-setup-gated")
