"""Fixture-only owner-local Forms title/publication admission.

Hard-gated live entry. Only synthetic credentials and disposable journals.
"""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import gettempdir
import re
import sys
import time
from urllib.parse import quote

import requests

from .contracts import ProviderError
from .google import USERINFO_URL, _EMAIL, _unique_json_object, _reject_json_constant
from .google_sheets_oauth import TokenCandidate, await_consent, exchange, load_client
from .google_forms_connection import GoogleFormsConnectionStore
from . import google_forms_provider as forms
from .store import Store
from .supervision import RuntimeLock

VERIFY_SECONDS = 90.0
REVIEW_SECONDS = 180.0
OPERATIONS = frozenset(forms.CAPABILITIES)
PROFILE = "forms"
FIXTURE_CLIENT_ID = "synthetic-forms-fixture.apps.googleusercontent.com"
FIXTURE_SECRET = "synthetic-forms-client-secret"
FIXTURE_EMAIL = "owner@example.test"
FIXTURE_KEY_REF = "VANCE_GOOGLE_FORMS_FIXTURE_ENCRYPTION_KEY"
_FIXTURE_TOKEN = re.compile(r"synthetic-forms-[A-Za-z0-9_-]{8,128}\Z", re.ASCII)
_FIXTURE_PREFIX = "vance-google-forms-setup-fixture-"


@dataclass(frozen=True)
class InitialReview:
    account_id: str
    expected_email: str = field(repr=False)
    form_ids: tuple[str, ...] = field(repr=False)
    scopes: tuple[str, ...]
    operations: tuple[str, ...]
    replaces_existing: bool
    account_context: str
    broad_forms_body_scope_disclosed: bool = True
    managed_account_policy_required_when_applicable: bool = True
    response_retention: str = "transient-only"


@dataclass(frozen=True)
class AccountReview:
    account_id: str
    verified_email: str = field(repr=False)
    verified_subject: str = field(repr=False)
    account_context: str
    form_ids: tuple[str, ...] = field(repr=False)


@dataclass(frozen=True)
class FormMetadata:
    form_id: str = field(repr=False)
    title: tuple[str, int, bool] | None = field(repr=False)
    document_title: tuple[str, int, bool] | None = field(repr=False)
    published: bool | None
    accepting_responses: bool | None
    fingerprint: str = field(repr=False)


@dataclass(frozen=True)
class AdmissionReview:
    account_id: str
    verified_email: str = field(repr=False)
    verified_subject: str = field(repr=False)
    forms: tuple[FormMetadata, ...] = field(repr=False)
    operations: tuple[str, ...]
    scopes: tuple[str, ...]
    expires_at: float
    replaces_existing: bool
    response_retention: str = "transient-only"

    @property
    def form_ids(self):
        return tuple(row.form_id for row in self.forms)


@dataclass(frozen=True)
class SetupProfile:
    client_file: Path = field(repr=False)
    client_id: str
    key_ref: str
    operations: tuple[str, ...]
    account_context: str


def _fault(code):
    return ProviderError("forms-setup-" + code)


def _fixture_root(root):
    return root.parent == Path(gettempdir()).resolve() and root.name.startswith(_FIXTURE_PREFIX)


def _fixture_file(path):
    # Only synthetic desktop JSON immediately under named disposable temp root.
    return _fixture_root(path.parent) and path.name == "fixture-desktop.json"


def validate_profile(config, config_path, *, checkout_root):
    """Pure host profile validation; never opens a peer or own credential file."""
    try:
        own = config["google_forms"]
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
        if type(context) is not str or context not in ("personal", "workspace-managed"):
            raise ValueError()
        ref = own.get("encryption_key_env")
        if ref != FIXTURE_KEY_REF:
            raise ValueError()
        client_id = own.get("client_id")
        if client_id != FIXTURE_CLIENT_ID:
            raise ValueError()
        raw = own["client_secrets_file"]
        if type(raw) is not str or not Path(raw).is_absolute():
            raise ValueError()
        client = Path(raw).resolve()
        config_dir = Path(config_path).resolve().parent
        state = (config_dir / Path(config["state_directory"])).resolve()
        repo = Path(checkout_root).resolve()
        if client.is_relative_to(state) or client.is_relative_to(repo) or not _fixture_file(client):
            raise ValueError()
        for name, peer in config.items():
            if name == "google_forms" or type(peer) is not dict:
                continue
            other_ref = peer.get("encryption_key_env")
            if type(other_ref) is str and other_ref.casefold() == ref.casefold():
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
    managed_access_ready=None,
    fixture_only=False,
    policy_ready=None,
    consent=None,
    token_exchange=None,
    clock=time.time,
    monotonic=time.monotonic,
    session=None,
):
    """Trusted host-only closed OAuth seam, gated before credential or browser access.

    No CLI in this slice calls it. Tests supply only disposable synthetic client
    files, actual loopback callback and fake provider token endpoint.
    """

    def ready():
        return (
            _host_ready(transient_host_ready)
            and _host_ready(policy_ready)
            and (review.account_context == "personal" or _host_ready(managed_access_ready))
        )

    if (
        fixture_only is not True
        or type(profile) is not SetupProfile
        or type(review) is not InitialReview
        or not ready()
        or profile.client_id != FIXTURE_CLIENT_ID
        or profile.key_ref != FIXTURE_KEY_REF
        or not _fixture_file(profile.client_file.resolve())
        or review.expected_email != FIXTURE_EMAIL
        or not callable(consent)
        or consent is await_consent
        or not callable(token_exchange)
        or token_exchange is exchange
        or session is None
        or review.account_context not in ("personal", "workspace-managed")
        or review.account_context != profile.account_context
        or review.operations != profile.operations
        or review.scopes != tuple(sorted(forms.SCOPES))
    ):
        raise _fault("transient-host-required")
    desktop = load_client(profile.client_file, profile=PROFILE)
    if desktop.client_id != profile.client_id or desktop.client_secret != FIXTURE_SECRET:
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
    now = clock()
    if (
        type(candidate) is not TokenCandidate
        or type(candidate.access_token) is not str
        or not _FIXTURE_TOKEN.fullmatch(candidate.access_token)
        or type(candidate.scopes) is not frozenset
        or candidate.scopes != forms.SCOPES
        or type(now) not in (int, float)
        or not math.isfinite(now)
        or type(candidate.expires_at) not in (int, float)
        or not math.isfinite(candidate.expires_at)
        or not now < candidate.expires_at <= now + 86400
    ):
        raise _fault("token-unavailable")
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


def _form_metadata(value, selected):
    row = forms._form(value, selected)
    projected = forms._form_projection(row)
    fingerprint = sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
            "utf-8"
        )
    ).hexdigest()

    def label(key):
        raw = projected[key]
        return None if raw is None else (raw["text"], raw["characters"], raw["truncated"])

    return FormMetadata(
        selected,
        label("title"),
        label("document_title"),
        row["published"],
        row["accepting_responses"],
        fingerprint,
    )


class _SetupHttp:
    """Closed exact form title/publication metadata-only host setup transport."""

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
            raise ProviderError("forms-setup-connection-changed") from None
        if not valid:
            raise ProviderError("forms-setup-connection-changed")
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or not now < self.candidate.expires_at <= now + 86400
        ):
            raise ProviderError("forms-setup-token-unavailable")
        if not math.isfinite(remaining) or remaining <= 0:
            raise ProviderError("forms-setup-deadline")
        return remaining

    def request(self, kind, deadline, *, selected=None):
        remaining = self.checkpoint(deadline)
        if kind == "identity" and selected is None:
            url, params = USERINFO_URL, {}
        elif kind == "metadata":
            url, params = (
                forms.API + "/forms/" + quote(forms.form_id(selected, argument=True), safe=""),
                {"fields": forms.FORM_FIELDS},
            )
        else:
            raise ProviderError("forms-setup-request-invalid")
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
                        401: "forms-setup-token-unavailable",
                        403: "forms-setup-access-denied",
                        404: "forms-setup-form-not-found",
                        429: "forms-setup-rate-limited",
                    }.get(response.status_code, "forms-setup-http-error")
                    if type(response.status_code) is int
                    else "forms-setup-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("forms-setup-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self.checkpoint(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("forms-setup-response-invalid")
                size += len(chunk)
                if size > forms.MAX_RESPONSE:
                    raise ProviderError("forms-setup-response-limit")
                chunks.append(chunk)
            value = json.loads(
                b"".join(chunks).decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict or "error" in value:
                raise ProviderError("forms-setup-response-invalid")
        except requests.RequestException:
            raise ProviderError("forms-setup-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("forms-setup-response-invalid") from None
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
            or not forms._SUBJECT.fullmatch(subject)
            or (self.subject is not None and subject != self.subject)
            or value.get("email_verified") is not True
            or type(email) is not str
            or len(email) > 254
            or not _EMAIL.fullmatch(email)
            or email.casefold() != self.expected_email.casefold()
        ):
            raise ProviderError("forms-setup-identity-mismatch")
        forms._identity(value, subject)
        if ("hd" in value) != (self.account_context == "workspace-managed"):
            raise _fault("account-context-mismatch")
        self.subject = subject
        return subject, email

    def verify_forms(self, ids, *, deadline=None):
        deadline = self.monotonic() + VERIFY_SECONDS if deadline is None else deadline
        first = self.identity(deadline)
        rows = tuple(
            _form_metadata(self.request("metadata", deadline, selected=selected), selected)
            for selected in ids
        )
        if self.identity(deadline) != first:
            raise _fault("identity-mismatch")
        self.checkpoint(deadline)
        return first, rows


def setup_owner_forms(
    store,
    manager,
    account_id,
    form_ids,
    expected_email,
    *,
    account_context,
    transient_host_ready,
    managed_access_ready=None,
    confirm_initial,
    acquire_candidate,
    confirm_account,
    confirm_admission,
    operations=(forms.FORM_GET,),
    fixture_only=False,
    policy_ready=None,
    replace_existing=False,
    session=None,
    monotonic=time.monotonic,
):
    """Trusted fixture admission only, never model/SMS or a real credential entry."""
    if fixture_only is not True or not _host_ready(transient_host_ready) or not _host_ready(policy_ready):
        raise _fault("transient-host-required")
    if account_context not in ("personal", "workspace-managed") or (
        account_context == "workspace-managed" and not _host_ready(managed_access_ready)
    ):
        raise _fault("managed-access-unverified")
    if (
        type(manager) is not GoogleFormsConnectionStore
        or manager.namespace != forms.NAMESPACE
        or type(account_id) is not str
        or not forms._ACCOUNT.fullmatch(account_id)
        or expected_email != FIXTURE_EMAIL
        or session is None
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
    ids = tuple(sorted(forms.admitted_ids(form_ids)))
    state = Path(store.path).resolve().parent
    if isinstance(store, Store) or not _fixture_root(state):
        raise _fault("fixture-store-required")
    if Path(
        store.path
    ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "google-forms" / (
        forms.NAMESPACE + ".sqlite3"
    ):
        raise ProviderError("forms-setup-store-mismatch")
    lock = RuntimeLock(state / "runtime/worker.lock")
    if not lock.claim():
        lock.close()
        raise ProviderError("forms-setup-owner-worker-active")
    client = None
    try:
        owner_epoch = _owner_epoch(store, account_id)
        status, revision = manager.status(account_id), manager.revision(account_id)
        epoch = store.read_admission_epoch(forms.NAMESPACE, account_id)
        if (
            status.get("reason")
            not in {"not-connected", "connected", "revoked", "expired", "owner-epoch-changed"}
            or type(epoch) is not int
            or epoch < 0
            or type(revision) is not int
            or not 0 <= revision < 2**63 - 1
        ):
            raise ProviderError("forms-setup-connection-unavailable")
        with store.read_db() as db:
            mirror = Store._read_connection(db, forms.NAMESPACE, account_id)
        if (mirror["revision"] if mirror else 0) != revision:
            raise ProviderError("forms-setup-connection-unavailable")
        existing = status.get("connected") is True
        replacing = revision > 0
        if existing and not store.read_connection_current(forms.NAMESPACE, account_id, revision, epoch):
            raise ProviderError("forms-setup-connection-unavailable")
        if replacing and not replace_existing:
            raise ProviderError("forms-setup-explicit-replacement-required")
        previous = manager.load(account_id) if existing else None
        if existing and previous is None:
            raise ProviderError("forms-setup-connection-unavailable")

        def current():
            try:
                return (
                    _host_ready(transient_host_ready)
                    and _host_ready(policy_ready)
                    and (account_context == "personal" or _host_ready(managed_access_ready))
                    and _owner_epoch(store, account_id) == owner_epoch
                    and store.read_admission_epoch(forms.NAMESPACE, account_id) == epoch
                    and manager.revision(account_id) == revision
                )
            except (ProviderError, OSError, ValueError):
                return False

        initial = InitialReview(
            account_id,
            expected_email,
            ids,
            tuple(sorted(forms.SCOPES)),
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
            or candidate.scopes != forms.SCOPES
            or type(candidate.access_token) is not str
            or not 1 <= len(candidate.access_token) <= 4096
            or not _FIXTURE_TOKEN.fullmatch(candidate.access_token)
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
        verified, reviewed = client.verify_forms(ids, deadline=min(deadline, monotonic() + VERIFY_SECONDS))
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
                    tuple(sorted(forms.SCOPES)),
                    candidate.expires_at,
                    replacing,
                )
            )
            is not True
        ):
            raise _fault("cancelled-after-consent")
        client.checkpoint(deadline)
        verified, final = client.verify_forms(ids, deadline=min(deadline, monotonic() + VERIFY_SECONDS))
        if verified != identity or final != reviewed:
            raise _fault("form-changed")
        client.checkpoint(deadline)
        published = manager.publish(
            account_id,
            expected_revision=revision,
            expected_epoch=epoch,
            credentials={
                "subject": subject,
                "scopes": sorted(forms.SCOPES),
                "form_ids": list(ids),
                "access_token": candidate.access_token,
                "expires_at": candidate.expires_at,
            },
        )
        bound = manager.load(account_id)
        if (
            type(bound) is not forms.GoogleFormsGrant
            or bound.revision != published
            or bound.revision != revision + 1
            or bound.subject != subject
            or bound.form_ids != ids
            or bound.scopes != forms.SCOPES
            or not store.read_connection_current(
                forms.NAMESPACE, account_id, bound.revision, bound.account_epoch
            )
        ):
            raise _fault("publication-unverified")
        return {
            "connected": True,
            "revision": bound.revision,
            "admitted_form_count": len(ids),
            "fixture_only": True,
            "live_provider_verified": False,
            "identity_and_exact_form_access_verified": True,
            "ownership_verified": False,
            "responses_retrieved": False,
            "setup_response_metadata_persisted": False,
        }
    finally:
        if client is not None:
            client.close()
        lock.close()


def main(argv=None):
    """No live entry until host transient-retention and managed gates are accepted."""
    print(
        "Forms setup is not enabled: verified transient host, provider policy, separate desktop registration and consent are required.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
