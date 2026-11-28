"""Fixture-only owner-local Classroom metadata admission.

Actual CLI is gated until independently accepted transient host presentation,
disposal, school access and app consent. No grade/roster/submission or task reads.
"""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote

import requests

from .contracts import ProviderError
from .google import USERINFO_URL, _EMAIL, _unique_json_object, _reject_json_constant
from .google_sheets_oauth import TokenCandidate, await_consent, exchange, load_client, _CLIENT_ID
from .google_classroom_connection import GoogleClassroomConnectionStore
from . import google_classroom_provider as classroom
from .store import Store
from .supervision import RuntimeLock

VERIFY_SECONDS = 90.0
REVIEW_SECONDS = 180.0
OPERATIONS = frozenset(classroom.CAPABILITIES)
PROFILE = "classroom"


@dataclass(frozen=True)
class InitialReview:
    account_id: str
    expected_email: str = field(repr=False)
    course_ids: tuple[str, ...] = field(repr=False)
    scopes: tuple[str, ...]
    operations: tuple[str, ...]
    replaces_existing: bool
    account_context: str
    own_grade_scope_disclosed: bool = True
    school_admin_policy_required_when_applicable: bool = True
    response_retention: str = "transient-only"


@dataclass(frozen=True)
class AccountReview:
    account_id: str
    verified_email: str = field(repr=False)
    verified_subject: str = field(repr=False)
    account_context: str
    course_ids: tuple[str, ...] = field(repr=False)


@dataclass(frozen=True)
class CourseMetadata:
    course_id: str = field(repr=False)
    name: str = field(repr=False)
    name_characters: int
    name_truncated: bool
    state: str
    updated_at: str = field(repr=False)
    fingerprint: str = field(repr=False)


@dataclass(frozen=True)
class AdmissionReview:
    account_id: str
    verified_email: str = field(repr=False)
    verified_subject: str = field(repr=False)
    courses: tuple[CourseMetadata, ...] = field(repr=False)
    operations: tuple[str, ...]
    scopes: tuple[str, ...]
    expires_at: float
    replaces_existing: bool
    response_retention: str = "transient-only"

    @property
    def course_ids(self):
        return tuple(row.course_id for row in self.courses)


@dataclass(frozen=True)
class SetupProfile:
    client_file: Path = field(repr=False)
    client_id: str
    key_ref: str
    operations: tuple[str, ...]
    account_context: str


def _fault(code):
    return ProviderError("classroom-setup-" + code)


def validate_profile(config, config_path, *, checkout_root):
    """Pure host profile validation; never opens a peer or own credential file."""
    try:
        own = config["google_classroom"]
        if (
            type(config) is not dict
            or type(own) is not dict
            or own.get("enabled") is not True
            or own.get("metadata_retention") != "transient-only"
            or any(
                key in own
                for key in ("token", "access_token", "refresh_token", "client_secret", "encryption_key")
            )
        ):
            raise ValueError()
        operations = own.get("operations")
        if (
            type(operations) is not list
            or not operations
            or any(type(op) is not str or op not in OPERATIONS for op in operations)
            or len(operations) != len(set(operations))
        ):
            raise ValueError()
        context = own.get("account_context")
        if type(context) is not str or context not in ("personal", "school-managed"):
            raise ValueError()
        ref = own.get("encryption_key_env")
        if (
            type(ref) is not str
            or len(ref) > 102
            or not re.fullmatch(r"VANCE_GOOGLE_CLASSROOM_[A-Z0-9_]*ENCRYPTION_KEY", ref)
        ):
            raise ValueError()
        client_id = own.get("client_id")
        if type(client_id) is not str or not _CLIENT_ID.fullmatch(client_id):
            raise ValueError()
        raw = own["client_secrets_file"]
        if type(raw) is not str or not Path(raw).is_absolute():
            raise ValueError()
        client = Path(raw).resolve()
        config_dir = Path(config_path).resolve().parent
        state = (config_dir / Path(config["state_directory"])).resolve()
        repo = Path(checkout_root).resolve()
        if client.is_relative_to(state) or client.is_relative_to(repo):
            raise ValueError()
        own_value = os.environ.get(ref)
        for name, peer in config.items():
            if name == "google_classroom" or type(peer) is not dict:
                continue
            other_ref = peer.get("encryption_key_env")
            if type(other_ref) is str and (
                other_ref.casefold() == ref.casefold()
                or own_value
                and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", other_ref)
                and os.environ.get(other_ref) == own_value
            ):
                raise ValueError()
            if peer.get("client_id") == client_id:
                raise ValueError()
            other = peer.get("client_secrets_file")
            if type(other) is str and (config_dir / Path(other)).resolve() == client:
                raise ValueError()
        return SetupProfile(client, client_id, ref, tuple(sorted(operations)), context)
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise _fault("profile-unavailable") from None


def acquire_desktop_candidate(
    profile,
    review,
    *,
    transient_host_ready,
    school_access_ready=None,
    consent=await_consent,
    token_exchange=exchange,
    clock=time.time,
    monotonic=time.monotonic,
    session=None,
):
    """Trusted host-only closed OAuth seam, gated before credential or browser access.

    No CLI in this slice calls it. Tests supply only disposable synthetic client
    files, actual loopback callback and fake provider token endpoint.
    """

    def ready():
        return _host_ready(transient_host_ready) and (
            review.account_context == "personal" or _host_ready(school_access_ready)
        )

    if (
        type(profile) is not SetupProfile
        or type(review) is not InitialReview
        or not ready()
        or review.account_context not in ("personal", "school-managed")
        or review.account_context != profile.account_context
        or review.operations != profile.operations
        or review.scopes != tuple(sorted(classroom.SCOPES))
    ):
        raise _fault("transient-host-required")
    desktop = load_client(profile.client_file, profile=PROFILE)
    if desktop.client_id != profile.client_id:
        raise _fault("client-identity-mismatch")
    if not ready():
        raise _fault("transient-host-required")
    proof = consent(desktop, review.expected_email, profile=PROFILE, monotonic=monotonic)
    if not ready():
        raise _fault("transient-host-required")
    candidate = token_exchange(
        desktop, proof, session=session, clock=clock, monotonic=monotonic, profile=PROFILE
    )
    if not ready():
        raise _fault("transient-host-required")
    return candidate


def _host_ready(check):
    try:
        return callable(check) and check() is True
    except Exception:
        return False


def _owner_epoch(store, owner):
    try:
        account = store.account(owner)
        if (
            account.get("enabled") not in (True, 1)
            or account.get("provisioned") not in (True, 1)
            or account.get("sms_provider") in (None, "local")
            or type(account.get("epoch")) is not int
            or account["epoch"] < 0
        ):
            raise ValueError()
        return account["epoch"]
    except (ProviderError, ValueError, TypeError, KeyError, OSError, AttributeError):
        raise _fault("owner-unavailable") from None


def _course_metadata(value, selected):
    row = classroom._course(value, selected)
    label = classroom._course_projection(row)["name"]
    fingerprint = sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
            "utf-8"
        )
    ).hexdigest()
    return CourseMetadata(
        selected,
        label["text"],
        label["characters"],
        label["truncated"],
        row["state"],
        row["updated_at"],
        fingerprint,
    )


class _SetupHttp:
    """Closed student-membership/course metadata-only host setup transport."""

    def __init__(
        self, candidate, expected_email, subject, current, clock, monotonic, session, account_context
    ):
        self.account_context = account_context
        self.candidate, self.expected_email, self.subject = candidate, expected_email, subject
        self.current, self.clock, self.monotonic = current, clock, monotonic
        self.http = requests.Session() if session is None else session
        self.owns_http = session is None
        if isinstance(self.http, requests.Session):
            self.http.trust_env = False
            self.http.auth = None
            self.http.verify = True
            self.http.cert = None
            self.http.proxies.clear()

    def close(self):
        if self.owns_http:
            self.http.close()

    def checkpoint(self, deadline):
        try:
            valid = self.current() is True
            now = self.clock()
            remaining = deadline - self.monotonic()
        except Exception:
            raise ProviderError("classroom-setup-connection-changed") from None
        if not valid:
            raise ProviderError("classroom-setup-connection-changed")
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or not now < self.candidate.expires_at <= now + 86400
        ):
            raise ProviderError("classroom-setup-token-unavailable")
        if not math.isfinite(remaining) or remaining <= 0:
            raise ProviderError("classroom-setup-deadline")
        return remaining

    def request(self, kind, deadline, *, selected=None):
        remaining = self.checkpoint(deadline)
        if kind == "identity" and selected is None:
            url, params = USERINFO_URL, {}
        elif kind == "membership" and selected is None:
            url, params = (
                classroom.API + "/courses",
                {
                    "studentId": "me",
                    "courseStates": "ACTIVE",
                    "pageSize": str(classroom.MEMBERSHIP_LIMIT),
                    "fields": classroom.MEMBERSHIP_FIELDS,
                },
            )
        elif kind == "metadata":
            url, params = (
                classroom.API + "/courses/" + quote(classroom.course_id(selected, argument=True), safe=""),
                {"fields": classroom.COURSE_FIELDS},
            )
        else:
            raise ProviderError("classroom-setup-request-invalid")
        response = None
        try:
            if isinstance(self.http, requests.Session):
                self.http.cookies.clear()
            response = self.http.request(
                "GET",
                url,
                params=params,
                headers={
                    "Authorization": "Bearer " + self.candidate.access_token,
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                },
                timeout=(min(5.0, remaining), min(15.0, remaining)),
                allow_redirects=False,
                stream=True,
            )
            if type(response.status_code) is not int or response.status_code != 200:
                code = (
                    {
                        401: "classroom-setup-token-unavailable",
                        403: "classroom-setup-access-denied",
                        404: "classroom-setup-course-not-found",
                        429: "classroom-setup-rate-limited",
                    }.get(response.status_code, "classroom-setup-http-error")
                    if type(response.status_code) is int
                    else "classroom-setup-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("classroom-setup-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self.checkpoint(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("classroom-setup-response-invalid")
                size += len(chunk)
                if size > classroom.MAX_RESPONSE:
                    raise ProviderError("classroom-setup-response-limit")
                chunks.append(chunk)
            value = json.loads(
                b"".join(chunks).decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("classroom-setup-response-invalid")
        except requests.RequestException:
            raise ProviderError("classroom-setup-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("classroom-setup-response-invalid") from None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self.checkpoint(deadline)
        return value

    def identity(self, deadline):
        value = self.request("identity", deadline)
        subject, email = value.get("sub"), value.get("email")
        if (
            type(subject) is not str
            or not classroom._SUBJECT.fullmatch(subject)
            or (self.subject is not None and subject != self.subject)
            or value.get("email_verified") is not True
            or type(email) is not str
            or len(email) > 254
            or not _EMAIL.fullmatch(email)
            or email.casefold() != self.expected_email.casefold()
        ):
            raise ProviderError("classroom-setup-identity-mismatch")
        classroom._identity(value, subject)
        if ("hd" in value) != (self.account_context == "school-managed"):
            raise _fault("account-context-mismatch")
        self.subject = subject
        return subject, email

    def verify_courses(self, ids, *, deadline=None):
        deadline = self.monotonic() + VERIFY_SECONDS if deadline is None else deadline
        first = self.identity(deadline)
        membership = self.request("membership", deadline)
        for selected in ids:
            classroom._enrolled(membership, selected)
        rows = tuple(
            _course_metadata(self.request("metadata", deadline, selected=selected), selected)
            for selected in ids
        )
        membership = self.request("membership", deadline)
        for selected in ids:
            classroom._enrolled(membership, selected)
        if self.identity(deadline) != first:
            raise _fault("identity-mismatch")
        self.checkpoint(deadline)
        return first, rows


def setup_owner_classroom(
    store,
    manager,
    account_id,
    course_ids,
    expected_email,
    *,
    account_context,
    transient_host_ready,
    school_access_ready=None,
    confirm_initial,
    acquire_candidate,
    confirm_account,
    confirm_admission,
    operations=(classroom.COURSE_GET, classroom.COURSEWORK_LIST),
    replace_existing=False,
    session=None,
    monotonic=time.monotonic,
):
    """Trusted fixture admission only, never model/SMS or a real credential entry."""
    if not _host_ready(transient_host_ready):
        raise _fault("transient-host-required")
    if account_context not in ("personal", "school-managed") or (
        account_context == "school-managed" and not _host_ready(school_access_ready)
    ):
        raise _fault("school-access-unverified")
    if (
        type(manager) is not GoogleClassroomConnectionStore
        or manager.namespace != classroom.NAMESPACE
        or type(account_id) is not str
        or not classroom._ACCOUNT.fullmatch(account_id)
        or type(expected_email) is not str
        or len(expected_email) > 254
        or not _EMAIL.fullmatch(expected_email)
        or type(replace_existing) is not bool
        or type(operations) not in (tuple, list)
        or not operations
        or any(type(op) is not str or op not in OPERATIONS for op in operations)
        or len(set(operations)) != len(operations)
        or not all(
            callable(callback)
            for callback in (
                confirm_initial,
                acquire_candidate,
                confirm_account,
                confirm_admission,
                monotonic,
            )
        )
    ):
        raise _fault("arguments-invalid")
    ids = tuple(sorted(classroom.admitted_ids(course_ids)))
    state = Path(store.path).resolve().parent
    if Path(
        store.path
    ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "google-classroom" / (
        classroom.NAMESPACE + ".sqlite3"
    ):
        raise ProviderError("classroom-setup-store-mismatch")
    lock = RuntimeLock(state / "runtime/worker.lock")
    if not lock.claim():
        raise ProviderError("classroom-setup-owner-worker-active")
    client = None
    try:
        owner_epoch = _owner_epoch(store, account_id)
        status, revision = manager.status(account_id), manager.revision(account_id)
        epoch = store.read_admission_epoch(classroom.NAMESPACE, account_id)
        if (
            status.get("reason")
            not in {"not-connected", "connected", "revoked", "expired", "owner-epoch-changed"}
            or type(epoch) is not int
            or epoch < 0
            or type(revision) is not int
            or not 0 <= revision < 2**63 - 1
        ):
            raise ProviderError("classroom-setup-connection-unavailable")
        with store.read_db() as db:
            mirror = Store._read_connection(db, classroom.NAMESPACE, account_id)
        if (mirror["revision"] if mirror else 0) != revision:
            raise ProviderError("classroom-setup-connection-unavailable")
        existing = status.get("connected") is True
        replacing = revision > 0
        if existing and not store.read_connection_current(classroom.NAMESPACE, account_id, revision, epoch):
            raise ProviderError("classroom-setup-connection-unavailable")
        if replacing and not replace_existing:
            raise ProviderError("classroom-setup-explicit-replacement-required")
        previous = manager.load(account_id) if existing else None
        if existing and previous is None:
            raise ProviderError("classroom-setup-connection-unavailable")

        def current():
            try:
                return (
                    _host_ready(transient_host_ready)
                    and (account_context == "personal" or _host_ready(school_access_ready))
                    and _owner_epoch(store, account_id) == owner_epoch
                    and store.read_admission_epoch(classroom.NAMESPACE, account_id) == epoch
                    and manager.revision(account_id) == revision
                )
            except (ProviderError, OSError, ValueError):
                return False

        initial = InitialReview(
            account_id,
            expected_email,
            ids,
            tuple(sorted(classroom.SCOPES)),
            tuple(sorted(operations)),
            replacing,
            account_context,
        )
        if confirm_initial(initial) is not True:
            raise _fault("cancelled")
        if not current():
            raise _fault("connection-changed")
        candidate = acquire_candidate(initial)
        now = store.clock()
        if (
            type(candidate) is not TokenCandidate
            or type(candidate.scopes) is not frozenset
            or candidate.scopes != classroom.SCOPES
            or type(candidate.access_token) is not str
            or not 1 <= len(candidate.access_token) <= 4096
            or not classroom._TOKEN.fullmatch(candidate.access_token)
            or type(candidate.expires_at) not in (int, float)
            or not math.isfinite(candidate.expires_at)
            or not now < candidate.expires_at <= now + 86400
            or not current()
        ):
            raise _fault("token-unavailable")
        client = _SetupHttp(
            candidate,
            expected_email,
            previous.subject if previous else None,
            current,
            store.clock,
            monotonic,
            session,
            account_context,
        )
        identity = client.identity(monotonic() + VERIFY_SECONDS)
        subject, email = identity
        deadline = monotonic() + REVIEW_SECONDS
        if confirm_account(AccountReview(account_id, email, subject, account_context, ids)) is not True:
            raise _fault("cancelled-after-consent")
        client.checkpoint(deadline)
        verified, reviewed = client.verify_courses(ids, deadline=min(deadline, monotonic() + VERIFY_SECONDS))
        if verified != identity:
            raise _fault("identity-mismatch")
        deadline = monotonic() + REVIEW_SECONDS
        if (
            confirm_admission(
                AdmissionReview(
                    account_id,
                    email,
                    subject,
                    reviewed,
                    tuple(sorted(operations)),
                    tuple(sorted(classroom.SCOPES)),
                    candidate.expires_at,
                    replacing,
                )
            )
            is not True
        ):
            raise _fault("cancelled-after-consent")
        client.checkpoint(deadline)
        verified, final = client.verify_courses(ids, deadline=min(deadline, monotonic() + VERIFY_SECONDS))
        if verified != identity or final != reviewed:
            raise _fault("course-changed")
        client.checkpoint(deadline)
        published = manager.publish(
            account_id,
            expected_revision=revision,
            expected_epoch=epoch,
            credentials={
                "subject": subject,
                "scopes": sorted(classroom.SCOPES),
                "course_ids": list(ids),
                "access_token": candidate.access_token,
                "expires_at": candidate.expires_at,
            },
        )
        bound = manager.load(account_id)
        if (
            type(bound) is not classroom.GoogleClassroomGrant
            or bound.revision != published
            or bound.revision != revision + 1
            or bound.subject != subject
            or bound.course_ids != ids
            or bound.scopes != classroom.SCOPES
            or not store.read_connection_current(
                classroom.NAMESPACE, account_id, bound.revision, bound.account_epoch
            )
        ):
            raise _fault("publication-unverified")
        return {
            "connected": True,
            "revision": bound.revision,
            "admitted_course_count": len(ids),
            "identity_and_enrolled_course_metadata_verified": True,
            "provider_coursework_read_verified": False,
            "setup_response_metadata_persisted": False,
        }
    finally:
        if client is not None:
            client.close()
        lock.close()


def main(argv=None):
    """No live entry until host transient-retention and school gates are accepted."""
    print(
        "Classroom setup is not enabled: verified transient host and applicable school access are required.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
