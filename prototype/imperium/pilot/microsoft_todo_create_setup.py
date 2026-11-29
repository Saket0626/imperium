"""Fixture-only private Microsoft To Do create-grant admission.

No live configuration or CLI can acquire a credential. Only the existing
signed closed desktop consent contract is exercised in disposable tests.
"""

from dataclasses import dataclass
import hmac
import json
from pathlib import Path
import re
import secrets
from tempfile import gettempdir
from urllib.parse import quote

from . import microsoft_todo_create_provider as create, microsoft_todo_provider as read
from . import todo_create_admission as admission
from .supervision import RuntimeLock
from .contracts import ProviderError
from .microsoft_todo_create_connection import MicrosoftTodoCreateConnectionStore
from .microsoft_todo_setup import (
    MAX_REVIEW_SECONDS,
    PublicClient,
    _MicrosoftReadSetup,
    _clock_value,
    _digest,
    _fault,
    _independent_setup_config,
    _serialized,
)

PROFILE = "todo-create"
REDIRECT_REGISTRATION = "http://localhost/vance-microsoft-todo-create"
FIXTURE_CLIENT = "acacacac-1234-5678-1234-abcdefabcdef"
FIXTURE_SUBJECT = "12345678-1234-1234-1234-1234567890ab"
FIXTURE_TOKEN = re.compile(r"synthetic-todo-create-[A-Za-z0-9_-]{8,128}\Z", re.ASCII)
FIXTURE_PREFIX = "vance-todo-create-setup-fixture-"
FIXTURE_KEY_REF = "VANCE_MICROSOFT_TODO_CREATE_FIXTURE_ENCRYPTION_KEY"


@dataclass(frozen=True)
class RuntimeProfile:
    """Canonical non-secret configuration values, not provider access proof."""

    client_id: str
    tenant_id: str
    expected_subject: str
    key_ref: str
    operations: tuple[str, ...] = (create.CREATE,)


def validate_runtime_profile(config):
    """Strict independent write profile, without loading any credential or contacting provider."""
    try:
        own = config["microsoft_todo_create"]
        if (
            type(config) is not dict
            or type(own) is not dict
            or set(own)
            != {"enabled", "operations", "client_id", "tenant_id", "expected_subject", "encryption_key_env"}
            or own["enabled"] is not True
            or own["operations"] != [create.CREATE]
        ):
            raise ValueError()
        client_id, tenant_id, subject = (
            read.principal_id(own[key]) for key in ("client_id", "tenant_id", "expected_subject")
        )
        ref = own["encryption_key_env"]
        if (
            type(ref) is not str
            or len(ref) > 127
            or not re.fullmatch(r"VANCE_MICROSOFT_TODO_CREATE_[A-Z0-9_]*ENCRYPTION_KEY", ref)
        ):
            raise ValueError()
        microsoft_peers = {
            "microsoft_todo",
            "outlook_mail",
            "outlook_calendar",
            "outlook_contacts",
            "onedrive",
            "microsoft_onenote",
            "microsoft_teams",
        }
        for name, peer in config.items():
            if name == "microsoft_todo_create":
                continue
            if name in microsoft_peers:
                if type(peer) is not dict:
                    raise ValueError()
                candidate = peer.get("client_id")
                if peer.get("enabled") is True and candidate is None:
                    raise ValueError()
                if candidate is not None and read.principal_id(candidate) == client_id:
                    raise ValueError()
            if type(peer) is not dict:
                continue
            candidate = peer.get("client_id")
            other_ref = peer.get("encryption_key_env")
            if (
                type(candidate) is str
                and candidate.casefold() == client_id.casefold()
                or type(other_ref) is str
                and other_ref.casefold() == ref.casefold()
            ):
                raise ValueError()
        return RuntimeProfile(client_id, tenant_id, subject, ref)
    except (ProviderError, ValueError, TypeError, AttributeError, KeyError):
        raise _fault("configuration-unavailable", PROFILE) from None


def validate_profile(config, client):
    """Fixture-only profile validation before any secret or browser access."""
    _independent_setup_config(config, client, PROFILE)
    runtime = validate_runtime_profile(config)
    own = config["microsoft_todo_create"]
    if (
        client.client_id != FIXTURE_CLIENT
        or runtime.client_id != client.client_id
        or own.get("enabled") is not True
        or own.get("operations") != [create.CREATE]
        or own.get("encryption_key_env") != FIXTURE_KEY_REF
        or own.get("tenant_id") != client.tenant_id
        or own.get("expected_subject") != FIXTURE_SUBJECT
        or any(
            key in own
            for key in ("access_token", "refresh_token", "token", "client_secret", "encryption_key")
        )
    ):
        raise _fault("configuration-unavailable", PROFILE)
    return FIXTURE_SUBJECT


class MicrosoftTodoCreateSetup(_MicrosoftReadSetup):
    _PROFILE = PROFILE
    _NAMESPACE = create.NAMESPACE
    _MANAGER = MicrosoftTodoCreateConnectionStore
    _state: str
    _review: tuple | None

    def __init__(
        self,
        store,
        manager,
        account_id,
        client,
        *,
        fixture_only=False,
        expected_subject,
        replace_existing=False,
        session=None,
        launch_browser=None,
        **kwargs,
    ):
        state = Path(store.path).resolve().parent
        if (
            fixture_only is not True
            or state.parent != Path(gettempdir()).resolve()
            or not state.name.startswith(FIXTURE_PREFIX)
            or Path(store.path).resolve() != state / "pilot.sqlite3"
            or type(manager) is not MicrosoftTodoCreateConnectionStore
            or manager.path.resolve() != state / "microsoft-todo-create" / (create.NAMESPACE + ".sqlite3")
            or type(client) is not PublicClient
            or client.client_id != FIXTURE_CLIENT
            or expected_subject != FIXTURE_SUBJECT
            or session is None
            or not callable(launch_browser)
        ):
            raise self._fault("fixture-only-required")
        self._scope_pin = None
        self._initial = None
        self._selection = None
        self._expected_subject = expected_subject
        self._prior_identity = None
        self._guard = RuntimeLock(state / "runtime/worker.lock")
        if not self._guard.claim():
            self._guard.close()
            raise self._fault("owner-worker-active")
        try:
            super().__init__(
                store, manager, account_id, client, session=session, launch_browser=launch_browser, **kwargs
            )
            fence = admission.current_fence(store, account_id)
            if fence is None or fence.revision != self._revision:
                raise self._fault("connection-unavailable")
            status = manager.status(account_id)
            if status.get("reason") not in {
                "not-connected",
                "connected",
                "expired",
                "owner-epoch-changed",
                "revoked",
            }:
                raise self._fault("connection-unavailable")
            if type(replace_existing) is not bool or (self._revision > 0 and not replace_existing):
                raise self._fault("explicit-replacement-required")
            prior = manager.load(account_id)
            if prior is not None:
                self._prior_identity = (prior.subject, prior.tenant_id)
                if self._prior_identity != (expected_subject, client.tenant_id):
                    raise self._fault("prior-identity-mismatch")
                with store.read_db() as db:
                    if not admission.current(
                        db, account_id, {"revision": prior.revision, "admission_epoch": prior.account_epoch}
                    ):
                        raise self._fault("connection-unavailable")
            elif status.get("connected") is True:
                raise self._fault("connection-unavailable")
            self._check()
        except BaseException:
            if hasattr(self, "_lock"):
                self.close()
            else:
                self._guard.close()
            raise

    def _snapshot(self):
        fence = admission.current_fence(self._store, self._account)
        revision = self._manager.revision(self._account)
        if fence is None or fence.revision != revision:
            raise self._fault("owner-or-grant-changed")
        with self._store.read_db() as db:
            row = db.execute(
                "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (self._account,)
            ).fetchone()
        if row is not None and (row["enabled"] or row["muted"]):
            raise self._fault("owner-unavailable")
        generation = row["generation"] if row is not None else 0
        if type(generation) is not int or generation < 0:
            raise self._fault("owner-unavailable")
        if self._scope_pin is None:
            self._scope_pin = generation
        elif generation != self._scope_pin:
            raise self._fault("owner-or-grant-changed")
        return fence.owner_epoch, fence.admission_epoch, revision

    @_serialized
    def initial_review(self, selected_ids):
        if self._state != "new" or self._initial is not None:
            raise self._fault("review-unavailable")
        self._check()
        if type(selected_ids) not in (tuple, list):
            raise self._fault("selection-invalid")
        self._selection = tuple(sorted(create.admitted_ids(tuple(selected_ids))))
        payload = {
            "account_id": self._account,
            "subject": self._expected_subject,
            "tenant_id": self._client.tenant_id,
            "client_id": self._client.client_id,
            "list_ids": list(self._selection),
            "scopes": list(self._client.read_scopes),
            "operations": [create.CREATE],
            "broader_provider_write_scope_disclosed": True,
            "local_create_only": True,
            "replaces_revision": self._revision,
            "review_id": secrets.token_urlsafe(24),
        }
        digest = _digest(payload)
        self._initial = (digest, _clock_value(self._monotonic) + MAX_REVIEW_SECONDS)
        return json.loads(json.dumps(payload)) | {"digest": digest}

    @_serialized
    def start(self, initial_digest=None):
        if self._initial is None or self._selection is None:
            raise self._fault("initial-review-required")
        try:
            self._check()
            expected, deadline = self._initial
            self._initial = None
            if (
                type(initial_digest) is not str
                or not initial_digest.isascii()
                or not hmac.compare_digest(initial_digest, expected)
                or _clock_value(self._monotonic) >= deadline
            ):
                raise self._fault("review-changed-or-expired")
            return super().start()
        except BaseException:
            self.close()
            raise

    def _identity(self):
        credential = self._credential
        if (
            credential is None
            or not FIXTURE_TOKEN.fullmatch(credential.access_token)
            or credential.subject != self._expected_subject
            or credential.tenant != self._client.tenant_id
        ):
            raise self._fault("expected-principal-mismatch")
        if self._prior_identity is not None and self._prior_identity != (
            credential.subject,
            credential.tenant,
        ):
            raise self._fault("prior-identity-mismatch")
        me = self._graph("/me", {"$select": "id"})
        if set(me) - {"id", "@odata.context"} or read.principal_id(me.get("id")) != credential.subject:
            raise self._fault("principal-mismatch")
        if credential.tenant != read.PERSONAL_TENANT:
            value = self._graph("/organization", {"$select": "id"})
            rows = value.get("value")
            if (
                set(value) - {"value", "@odata.context"}
                or type(rows) is not list
                or len(rows) != 1
                or type(rows[0]) is not dict
                or set(rows[0]) != {"id"}
                or read.principal_id(rows[0]["id"]) != credential.tenant
            ):
                raise self._fault("tenant-mismatch")

    def _exact_metadata(self):
        assert self._selection is not None
        self._identity()
        rows = []
        for selected in self._selection:
            value = self._graph("/me/todo/lists/" + quote(selected, safe=""), {"$select": read._LIST_FIELDS})
            item = read._list_metadata(value, selected)
            if (
                set(value)
                - set(read._LIST_FIELDS.split(","))
                - {"@odata.context", "@odata.etag", "@odata.type"}
                or item["is_shared"] is not False
                or item["well_known"] not in ("none", "defaultList")
            ):
                raise self._fault("list-not-private")
            rows.append(item)
        self._identity()
        self._check()
        return rows

    @_serialized
    def prepare(self):
        if self._state != "signed-in" or self._credential is None or self._selection is None:
            raise self._fault("review-unavailable")
        try:
            rows = self._exact_metadata()
            payload = {
                "account_id": self._account,
                "subject": self._credential.subject,
                "tenant_id": self._credential.tenant,
                "client_id": self._client.client_id,
                "scopes": list(self._client.read_scopes),
                "operations": [create.CREATE],
                "lists": rows,
                "expires_at": self._credential.expires_at,
                "replaces_revision": self._revision,
                "review_id": secrets.token_urlsafe(24),
                "broader_provider_write_scope_disclosed": True,
                "local_create_only": True,
            }
            digest = _digest(payload)
            self._review = (payload, digest, _clock_value(self._monotonic) + MAX_REVIEW_SECONDS)
            self._state = "review"
            return json.loads(json.dumps(payload)) | {"digest": digest}
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm(self, digest):
        if (
            self._state != "review"
            or self._review is None
            or self._credential is None
            or self._selection is None
        ):
            raise self._fault("review-unavailable")
        try:
            self._check()
            payload, expected, deadline = self._review
            if (
                type(digest) is not str
                or not digest.isascii()
                or not hmac.compare_digest(digest, expected)
                or _clock_value(self._monotonic) >= deadline
            ):
                raise self._fault("review-changed-or-expired")
            self._state = "confirming"
            self._review = None
            if self._exact_metadata() != payload["lists"]:
                raise self._fault("selected-list-changed")
            self._check()
            if _clock_value(self._monotonic) >= deadline:
                raise self._fault("review-changed-or-expired")
            c = self._credential
            revision = self._manager.publish(
                self._account,
                expected_revision=self._revision,
                expected_epoch=self._admission,
                credentials={
                    "subject": c.subject,
                    "tenant_id": c.tenant,
                    "scopes": list(self._client.read_scopes),
                    "list_ids": list(self._selection),
                    "access_token": c.access_token,
                    "expires_at": c.expires_at,
                },
            )
            current = self._manager.load(self._account)
            with self._store.read_db() as db:
                valid = (
                    current is not None
                    and current.revision == revision
                    and current.subject == c.subject
                    and current.tenant_id == c.tenant
                    and current.scopes == create.SCOPES
                    and current.list_ids == self._selection
                    and current.expires_at == c.expires_at
                    and admission.current(
                        db,
                        self._account,
                        {"revision": current.revision, "admission_epoch": current.account_epoch},
                    )
                )
            if not valid:
                raise self._fault("publication-unverified")
            self._state = "published"
            return {
                "connected": True,
                "fixture_only": True,
                "live_provider_verified": False,
                "revision": revision,
                "admitted_lists": len(self._selection),
                "identity_and_private_list_metadata_verified": True,
                "runtime_write_verified": False,
            }
        finally:
            self.close()

    @_serialized
    def close(self):
        self._initial = self._selection = None
        try:
            super().close()
        finally:
            self._guard.close()


def main(argv=None):
    import sys

    print(
        "Microsoft To Do create setup unavailable: independent eligible client, consent and verified central write host required.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
