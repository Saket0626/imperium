"""Explicit owner-local setup/revoke for separate Google Tasks create grant.

The provider scope is broader than VANCE's create-only operation. Setup is
private, interactive and independently reviewed; it never creates a task.
Local removal revokes only the saved VANCE grant, never the Google token.
"""

import argparse
from dataclasses import dataclass, field
from base64 import urlsafe_b64decode
from binascii import Error as Base64Error
import json
import math
import os
from pathlib import Path
import re
import sys
import time

from .contracts import ProviderError
from .google import _EMAIL
from .google_tasks_create_connection import GoogleTasksCreateConnectionStore
from .google_tasks_create_provider import CREATE, NAMESPACE, SCOPES, GoogleTasksCreateGrant
from .google_tasks_provider import _ACCOUNT, _SUBJECT, _TOKEN, admitted_ids
from .google_tasks_setup import ListMetadata, REVIEW_SECONDS, VERIFY_SECONDS, _SetupHttp, _owner_epoch
from .google_sheets_oauth import TokenCandidate, await_consent, exchange, load_client, _CLIENT_ID
from .supervision import RuntimeLock

PROFILE = "tasks-create"
CONFIG = "google_tasks_create"
KEY_PATTERN = r"VANCE_GOOGLE_TASKS_CREATE_[A-Z0-9_]*ENCRYPTION_KEY"
SCOPE_DISCLOSURE = "Google Tasks permission can create, edit, organize and delete all tasks. VANCE permits only separately reviewed top-level creation in exact selected lists. This setup creates no task."


def _fault(code):
    return ProviderError("tasks-create-setup-" + code)


def _ready(check):
    try:
        return callable(check) and check() is True
    except Exception:
        return False


@dataclass(frozen=True)
class CreateSetupProfile:
    client_file: Path = field(repr=False)
    client_id: str
    key_ref: str


@dataclass(frozen=True)
class CreateAdmissionFence:
    """Independent central write-admission mirror, NOT a ReadProvider row.

    Trusted host's current owner global epoch and create namespace epoch,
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
    operations: tuple[str, ...] = (CREATE,)
    scopes: tuple[str, ...] = tuple(sorted(SCOPES))
    provider_scope_disclosure: str = SCOPE_DISCLOSURE
    grants_only_create_locally: bool = True
    setup_creates_any_task: bool = False


@dataclass(frozen=True)
class FinalReview:
    account_id: str
    verified_email: str = field(repr=False)
    verified_subject: str = field(repr=False)
    lists: tuple[ListMetadata, ...] = field(repr=False)
    expires_at: float
    replaces_existing: bool
    operations: tuple[str, ...] = (CREATE,)
    scopes: tuple[str, ...] = tuple(sorted(SCOPES))
    provider_scope_disclosure: str = SCOPE_DISCLOSURE
    grants_only_create_locally: bool = True
    setup_creates_any_task: bool = False

    @property
    def tasklist_ids(self):
        return tuple(row.tasklist_id for row in self.lists)


def _key_material(value):
    try:
        raw = urlsafe_b64decode(value) if type(value) is str else b""
        return raw if len(raw) == 32 else None
    except (ValueError, TypeError, Base64Error):
        return None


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
            or own["operations"] != [CREATE]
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
                other_ref.upper().startswith("VANCE_GOOGLE_TASKS_CREATE_")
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
        return CreateSetupProfile(client, client_id, ref)
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise _fault("profile-unavailable") from None


def acquire_desktop_candidate(
    profile,
    review,
    *,
    write_host_ready,
    consent=await_consent,
    token_exchange=exchange,
    clock=time.time,
    monotonic=time.monotonic,
    session=None,
):
    """Trusted host-only exact online PKCE profile; fixture seam, no live CLI."""
    if (
        type(profile) is not CreateSetupProfile
        or type(review) is not InitialReview
        or not _ready(write_host_ready)
        or review.operations != (CREATE,)
        or review.scopes != tuple(sorted(SCOPES))
        or review.provider_scope_disclosure != SCOPE_DISCLOSURE
        or review.grants_only_create_locally is not True
        or review.setup_creates_any_task is not False
    ):
        raise _fault("write-host-required")
    desktop = load_client(profile.client_file, profile=PROFILE)
    if desktop.client_id != profile.client_id:
        raise _fault("client-identity-mismatch")
    if not _ready(write_host_ready):
        raise _fault("write-host-required")
    proof = consent(desktop, review.expected_email, profile=PROFILE, monotonic=monotonic)
    if not _ready(write_host_ready):
        raise _fault("write-host-required")
    candidate = token_exchange(
        desktop, proof, session=session, clock=clock, monotonic=monotonic, profile=PROFILE
    )
    if not _ready(write_host_ready):
        raise _fault("write-host-required")
    return candidate


def _snapshot(store, account_id, current_fence):
    try:
        value = current_fence(account_id)
        if type(value) is not CreateAdmissionFence or _owner_epoch(store, account_id) != value.owner_epoch:
            raise ValueError()
        return value
    except Exception:
        raise _fault("fence-unavailable") from None


def _worker_lock(state, held=None):
    path = state / "runtime/worker.lock"
    if held is not None:
        if (
            type(held) is not RuntimeLock
            or held.path.resolve() != path.resolve()
            or held.stream is None
            or held.stream.closed
        ):
            raise _fault("owner-worker-lock-invalid")
        return held, False
    lock = RuntimeLock(path)
    if not lock.claim():
        raise _fault("owner-worker-active")
    return lock, True


def setup_owner_tasks_create(
    store,
    manager,
    account_id,
    tasklist_ids,
    expected_email,
    *,
    current_fence,
    write_host_ready,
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

    current_fence(account_id) -> CreateAdmissionFence or None. Host callback
    passed to manager.on_change must CAS the namespace revision/admission epoch
    and owner epoch against that same authoritative central mirror atomically.
    No ReadProvider registration or namespace inference is performed here.
    """
    if not _ready(write_host_ready):
        raise _fault("write-host-required")
    if (
        type(manager) is not GoogleTasksCreateConnectionStore
        or manager.namespace != NAMESPACE
        or type(account_id) is not str
        or not _ACCOUNT.fullmatch(account_id)
        or type(expected_email) is not str
        or len(expected_email) > 254
        or not _EMAIL.fullmatch(expected_email)
        or expected_subject is not None
        and (type(expected_subject) is not str or not _SUBJECT.fullmatch(expected_subject))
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
    ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "google-tasks-create" / (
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
            type(previous) is not GoogleTasksCreateGrant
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
                    _ready(write_host_ready)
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
            type(bound) is not GoogleTasksCreateGrant
            or bound.revision != published
            or published != revision + 1
            or bound.subject != subject
            or bound.tasklist_ids != ids
            or bound.scopes != SCOPES
            or bound.account_epoch != latest.admission_epoch
            or latest.event != "connected"
            or latest.revision != published
            or latest.admission_epoch <= original.admission_epoch
            or not _ready(write_host_ready)
        ):
            raise _fault("publication-unverified")
        return {
            "saved_authorization": True,
            "revision": published,
            "list_count": len(ids),
            "expires_at": bound.expires_at,
            "identity_and_list_metadata_verified": True,
            "create_action_verified": False,
            "broader_provider_scope_disclosed": True,
        }
    finally:
        if client is not None:
            client.close()
        if owns_lock:
            lock.close()


@dataclass(frozen=True)
class RemovalReview:
    account_id: str
    protected_revision: int
    central_revision: int
    central_epoch: int
    protected_state: str
    central_event: str | None
    local_only: bool = True


def revoke_owner_tasks_create(
    store, manager, account_id, *, current_fence, confirm_remove, _held_lock=None, _expected_fence=None
):
    """Explicit local protected-grant removal, even for an abandoned stage.

    No provider call, plaintext token, client file or old task replay. The
    protected store's staged and central revisions are separately inspected.
    """
    if (
        type(manager) is not GoogleTasksCreateConnectionStore
        or manager.namespace != NAMESPACE
        or type(account_id) is not str
        or not _ACCOUNT.fullmatch(account_id)
        or not callable(current_fence)
        or not callable(confirm_remove)
    ):
        raise _fault("arguments-invalid")
    state = Path(store.path).resolve().parent
    if Path(
        store.path
    ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "google-tasks-create" / (
        NAMESPACE + ".sqlite3"
    ):
        raise _fault("store-mismatch")
    lock, owns_lock = _worker_lock(state, _held_lock)
    try:
        original = _snapshot(store, account_id, current_fence)
        if _expected_fence is not None and original != _expected_fence:
            raise _fault("connection-changed")
        row = manager._row(account_id)  # opaque encrypted row; no credential decryption
        revision = row[0] if row else 0
        status = row[2] if row else "not-connected"
        if (
            type(revision) is not int
            or not original.revision <= revision < 2**63 - 2
            or status not in {"not-connected", "pending-connect", "connected", "pending-revoke", "revoked"}
        ):
            raise _fault("connection-unavailable")
        if row is None and original.revision == 0:
            return {"removed": False, "already_absent": True, "provider_revoked": False}
        if status == "revoked" and revision == original.revision and original.event == "revoked":
            return {"removed": False, "already_absent": True, "provider_revoked": False}
        review = RemovalReview(
            account_id, revision, original.revision, original.admission_epoch, status, original.event
        )
        if confirm_remove(review) is not True:
            raise _fault("cancelled")
        if _snapshot(store, account_id, current_fence) != original or manager._row(account_id) != row:
            raise _fault("connection-changed")
        chosen = manager.revoke(
            account_id, expected_revision=revision, expected_epoch=original.admission_epoch
        )
        latest = _snapshot(store, account_id, current_fence)
        protected = manager.status(account_id)
        if (
            chosen != revision + 1
            or latest.event != "revoked"
            or latest.revision != chosen
            or latest.admission_epoch != original.admission_epoch + 1
            or protected.get("reason") != "revoked"
            or protected.get("revision") != chosen
            or manager.load(account_id) is not None
        ):
            raise _fault("removal-unverified")
        return {"removed": True, "already_absent": False, "provider_revoked": False, "revision": chosen}
    finally:
        if owns_lock:
            lock.close()


def _confirm_initial(review):
    print("VANCE | Google Tasks create authorization")
    print("Local owner:", review.account_id)
    print("Expected Google email:", review.expected_email)
    if review.expected_subject is not None:
        print("Pinned Google subject:", review.expected_subject)
    print("Exact task list IDs:", *review.tasklist_ids, sep="\n  ")
    print("Requested Google scopes:", *review.scopes, sep="\n  ")
    print(review.provider_scope_disclosure)
    print("Separate app and local grant; no refresh, billing, task import or task creation during setup.")
    if review.replaces_existing:
        print("This replaces the existing local create authorization and retires its pending work.")
    return (
        input("Type ALLOW TASK CREATE to open Google consent, or anything else to cancel: ")
        == "ALLOW TASK CREATE"
    )


def _confirm_admission(review):
    print("Verified Google email:", review.verified_email)
    print("Verified Google subject:", review.verified_subject)
    print("Exact selected list metadata (literal text):")
    for row in review.lists:
        # Inert escaped text in a private terminal, never executable markup.
        print(
            "  ",
            json.dumps(row.title, ensure_ascii=True),
            "[" + row.tasklist_id + "]",
            "(bounded title preview)" if row.title_truncated else "",
        )
    print("Authorization expires:", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(review.expires_at)))
    print(review.provider_scope_disclosure)
    return (
        input("Type SAVE TASK CREATE to save only this exact local grant, or anything else to cancel: ")
        == "SAVE TASK CREATE"
    )


def _confirm_remove(review):
    print("VANCE | Remove local Google Tasks create authorization")
    print("Local owner:", review.account_id)
    print("Protected revision/state:", review.protected_revision, review.protected_state)
    print("Central revision:", review.central_revision)
    print(
        "This removes the local saved create authorization and retires pending work. It does not delete tasks, remove Google consent, revoke a token at Google, or undo work already dispatched."
    )
    return (
        input("Type REMOVE LOCAL TASK CREATE to confirm, or anything else to cancel: ")
        == "REMOVE LOCAL TASK CREATE"
    )


def _tasklist_arg(value):
    try:
        from .google_tasks_provider import tasklist_id

        return tasklist_id(value, argument=True)
    except ProviderError:
        raise argparse.ArgumentTypeError("Exact stable task list ID required") from None


def _no_reparse(path):
    import stat

    for part in (path, *path.parents):
        info = part.lstat()
        if part.is_symlink() or getattr(info, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0
        ):
            raise _fault("unsafe-private-path")


def _host_ready_for_setup(config, config_path, store, account_id):
    # Build only the dedicated capability; never open peer providers or use
    # an existing task grant as proof of write admission. No provider calls.
    from .studio_owner import build_owner_pilot
    from .google_tasks_create_journal import TaskCreateJournal
    from . import studio_tasks_create

    probe = build_owner_pilot(
        {"state_directory": config["state_directory"], CONFIG: config[CONFIG]},
        store,
        None,
        account_id,
        allow_local_only=True,
        config_path=config_path,
    )
    try:
        return (
            type(getattr(probe, "tasks_create_manager", None)) is GoogleTasksCreateConnectionStore
            and type(getattr(probe, "tasks_create_journal", None)) is TaskCreateJournal
            and getattr(probe, "tasks_create_owner", None) == account_id
            and all(
                callable(getattr(studio_tasks_create, name, None))
                for name in (
                    "lists",
                    "respond_exact",
                    "dispatch_current",
                    "execute",
                    "central_receipt_matches",
                )
            )
        )
    finally:
        probe.close()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Private owner-local Google Tasks create admission or local removal."
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--account", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tasklist-id", type=_tasklist_arg, action="append")
    mode.add_argument("--revoke", action="store_true")
    parser.add_argument("--expected-email")
    parser.add_argument("--expected-subject")
    parser.add_argument("--replace-existing", action="store_true")
    args = parser.parse_args(argv)
    if args.revoke and (args.expected_email or args.expected_subject or args.replace_existing):
        parser.error("Local removal does not accept Gmail identity or replacement options")
    if not args.revoke and not args.expected_email:
        parser.error("Separate explicit expected Google email required")
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Tasks create setup requires a private interactive owner-local terminal.", file=sys.stderr)
        return 1
    from .config import read_config, secret
    from .store import Store
    from . import tasks_create_admission as admission

    lock = None
    try:
        if type(args.account) is not str or not _ACCOUNT.fullmatch(args.account):
            raise _fault("arguments-invalid")
        if not args.revoke and (
            len(args.expected_email) > 254
            or not _EMAIL.fullmatch(args.expected_email)
            or args.expected_subject is not None
            and not _SUBJECT.fullmatch(args.expected_subject)
        ):
            raise _fault("arguments-invalid")
        if not args.revoke:
            admitted_ids(tuple(args.tasklist_id))
        _no_reparse(args.config.absolute())
        config = read_config(args.config)
        # A disabled runtime entry may still be explicitly removed; no
        # enabling or editing config on disk. Existing exact key required.
        if args.revoke and type(config.get(CONFIG)) is dict and config[CONFIG].get("enabled") is False:
            config = config | {CONFIG: config[CONFIG] | {"enabled": True}}
        profile = validate_profile(config, args.config, checkout_root=Path.cwd())
        key = secret(config[CONFIG], "encryption_key_env")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}=", key) or _key_material(key) is None:
            raise _fault("protected-key-unavailable")
        raw_path = Path(config["state_directory"]).absolute() / "pilot.sqlite3"
        if not raw_path.is_file():
            raise _fault("owner-store-unavailable")
        _no_reparse(raw_path)
        path = raw_path.resolve()
        state = path.parent
        lock, _ = _worker_lock(state)
        store = Store(path)
        first = _snapshot(store, args.account, lambda owner: admission.current_fence(store, owner))
        manager = GoogleTasksCreateConnectionStore(
            state / "google-tasks-create",
            key,
            current_epoch=lambda owner: admission.admission_epoch(store, owner),
            on_change=lambda *values: admission.apply_change(
                store, *values, expected_owner_epoch=first.owner_epoch
            ),
            clock=store.clock,
        )

        def current(owner):
            return admission.current_fence(store, owner)

        if args.revoke:
            result = revoke_owner_tasks_create(
                store,
                manager,
                args.account,
                current_fence=current,
                confirm_remove=_confirm_remove,
                _held_lock=lock,
                _expected_fence=first,
            )
            print(
                "Removed local Google Tasks create authorization."
                if result["removed"]
                else "No saved local Google Tasks create authorization to remove."
            )
            print("Google consent/token was not revoked at Google. No tasks were changed.")
            return 0
        if not _host_ready_for_setup(config, args.config, store, args.account):
            raise _fault("write-host-required")

        def ready():
            return (
                _snapshot(store, args.account, current) == first
                and lock.stream is not None
                and not lock.stream.closed
            )

        def acquire(review):
            _no_reparse(Path(config[CONFIG]["client_secrets_file"]))
            return acquire_desktop_candidate(profile, review, write_host_ready=ready, clock=store.clock)

        # Publication itself intentionally advances the fence. The setup
        # function rechecks the exact new revision and owner after publish.
        result = setup_owner_tasks_create(
            store,
            manager,
            args.account,
            tuple(args.tasklist_id),
            args.expected_email,
            current_fence=current,
            write_host_ready=lambda: lock.stream is not None and not lock.stream.closed,
            confirm_initial=_confirm_initial,
            acquire_candidate=acquire,
            confirm_admission=_confirm_admission,
            expected_subject=args.expected_subject,
            replace_existing=args.replace_existing,
            _held_lock=lock,
            _expected_fence=first,
        )
        if result["saved_authorization"] is not True:
            raise _fault("publication-unverified")
        print(
            f"Saved separate local Google Tasks create authorization for {result['list_count']} exact list(s)."
        )
        print(
            "Identity and list metadata verified. No task was created; create work still needs exact separate in-app review."
        )
        return 0
    except (EOFError, KeyboardInterrupt):
        print(
            "Tasks create setup/removal cancelled. Google consent may exist independently of local admission.",
            file=sys.stderr,
        )
        return 1
    except (ProviderError, ValueError, TypeError, KeyError, AttributeError, OSError) as error:
        code = (
            error.code
            if isinstance(error, ProviderError)
            and re.fullmatch(r"(?:tasks-create|tasks|read-grant|google-oauth)-[a-z0-9-]{1,100}", error.code)
            else "tasks-create-setup-unverified"
        )
        print("Tasks create setup/removal not confirmed:", code, file=sys.stderr)
        print(
            "Check local authorization state before retrying; Google consent may exist independently. No task request was made.",
            file=sys.stderr,
        )
        return 1
    finally:
        if lock is not None:
            lock.close()


if __name__ == "__main__":
    # The central admission module imports the canonical dataclass/fence.
    # Running -m must not use a second __main__ type identity for that fence.
    from .google_tasks_create_setup import main as canonical_main

    sys.exit(canonical_main())
