"""Fixture-only OneNote desktop admission; no actual CLI consent before policy acceptance."""

import hmac
import json
from pathlib import Path
import re
import secrets
import sys
from urllib.parse import quote

from . import microsoft_onenote_provider as notes
from .contracts import ProviderError
from .microsoft_todo_setup import (
    MAX_REVIEW_SECONDS,
    PublicClient,
    _MicrosoftReadSetup,
    _clock_value,
    _digest,
    _independent_setup_config,
    _serialized,
)
from .microsoft_onenote_connection import OneNoteConnectionStore
from .store import Store
from .supervision import RuntimeLock

PROFILE = "onenote"
READ_SCOPES = tuple(sorted(notes.SCOPES))
REDIRECT_REGISTRATION = "http://localhost/vance-microsoft-onenote"
# Exact closed registration; the live setup entry remains disabled.
PROFILE_DEFINITION = ("microsoft-onenote", "microsoft_onenote", "/vance-microsoft-onenote", READ_SCOPES)


def _error(code):
    return ProviderError("microsoft-onenote-setup-" + code)


def _ready(check):
    try:
        return callable(check) and check() is True
    except Exception:
        return False


def _client_config(config, client):
    _independent_setup_config(config, client, PROFILE)
    own = config["microsoft_onenote"]
    ref = own.get("encryption_key_env")
    if (
        type(ref) is not str
        or len(ref) > 102
        or not re.fullmatch(r"VANCE_MICROSOFT_ONENOTE_[A-Z0-9_]*ENCRYPTION_KEY", ref)
        or own.get("enabled") is not True
        or own.get("metadata_retention") != "transient-only"
        or any(
            key in own
            for key in ("token", "access_token", "refresh_token", "client_secret", "encryption_key")
        )
        or notes.principal_id(own.get("tenant_id")) != client.tenant_id
    ):
        raise _error("configuration-unavailable")
    expected = notes.principal_id(own.get("expected_subject"))
    operations = own.get("operations")
    if (
        type(operations) is not list
        or not operations
        or any(type(op) is not str or op not in notes.CAPABILITIES for op in operations)
        or len(operations) != len(set(operations))
    ):
        raise _error("configuration-unavailable")
    return expected, tuple(sorted(operations))


class OneNoteSetup(_MicrosoftReadSetup):
    """Explicit private fixture setup; actual app registration and policy remain gated."""

    _PROFILE = PROFILE
    _NAMESPACE = notes.NAMESPACE
    _MANAGER = OneNoteConnectionStore

    def _fault(self, code):
        return _error(code)

    def __init__(
        self,
        store,
        manager,
        account_id,
        client,
        *,
        config,
        notebooks,
        sections,
        transient_host_ready,
        policy_ready,
        replace_existing=False,
        **kwargs,
    ):
        self._host_ready, self._policy_ready = transient_host_ready, policy_ready
        if not _ready(self._host_ready) or not _ready(self._policy_ready):
            raise self._fault("transient-host-policy-required")
        if (
            type(manager) is not OneNoteConnectionStore
            or type(client) is not PublicClient
            or client.profile != PROFILE
        ):
            raise self._fault("configuration-unavailable")
        self._expected_subject, self._operations = _client_config(config, client)
        ids, bindings = notes.admitted_targets(notebooks, sections)
        self._notebooks = tuple(sorted(ids))
        self._sections = tuple(
            notes.SectionBinding(notebook, section) for section, notebook in sorted(bindings.items())
        )
        state = Path(store.path).resolve().parent
        if Path(
            store.path
        ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "microsoft-onenote" / (
            notes.NAMESPACE + ".sqlite3"
        ):
            raise self._fault("owner-store-mismatch")
        self._runtime_lock = RuntimeLock(state / "runtime/worker.lock")
        if not self._runtime_lock.claim():
            self._runtime_lock.close()
            raise self._fault("owner-worker-active")
        try:
            super().__init__(store, manager, account_id, client, **kwargs)
            with store.read_db() as db:
                mirror = Store._read_connection(db, notes.NAMESPACE, account_id)
            status = manager.status(account_id)
            if (mirror["revision"] if mirror else 0) != self._revision or status.get("reason") not in {
                "not-connected",
                "connected",
                "revoked",
                "expired",
                "owner-epoch-changed",
            }:
                raise self._fault("connection-unavailable")
            if type(replace_existing) is not bool or self._revision > 0 and not replace_existing:
                raise self._fault("explicit-replacement-required")
            prior = manager.load(account_id)
            if prior is not None and not store.read_connection_current(
                notes.NAMESPACE, account_id, prior.revision, prior.account_epoch
            ):
                raise self._fault("connection-unavailable")
            if status.get("connected") is True and prior is None:
                raise self._fault("connection-unavailable")
            self._prior_identity = (prior.subject, prior.tenant_id) if prior is not None else None
            if prior is not None and (
                prior.subject != self._expected_subject or prior.tenant_id != client.tenant_id
            ):
                raise self._fault("prior-identity-mismatch")
            self._check()
        except BaseException:
            if hasattr(self, "_lock"):
                self.close()
            else:
                self._runtime_lock.close()
            raise

    def _snapshot(self):
        result = super()._snapshot()
        if self._store.account(self._account).get("sms_provider") in (None, "local"):
            raise self._fault("owner-unavailable")
        return result

    def _check(self):
        if not _ready(self._host_ready) or not _ready(self._policy_ready):
            raise self._fault("transient-host-policy-required")
        super()._check()

    @_serialized
    def close(self):
        try:
            super().close()
        finally:
            self._runtime_lock.close()

    def _graph(self, path, params):
        allowed = {"/me": {"$select": "id"}}
        if self._client.tenant_id != notes.PERSONAL_TENANT:
            allowed["/organization"] = {"$select": "id"}
        allowed.update(
            {
                "/me/onenote/notebooks/" + quote(identifier, safe=""): {"$select": notes.NOTEBOOK_FIELDS}
                for identifier in self._notebooks
            }
        )
        allowed.update(
            {
                "/me/onenote/sections/" + quote(binding.section_id, safe=""): {
                    "$select": notes.SECTION_FIELDS,
                    "$expand": notes.SECTION_EXPAND,
                }
                for binding in self._sections
            }
        )
        if path not in allowed or params != allowed[path]:
            raise self._fault("unsupported-setup-read")
        return super()._graph(path, params)

    @_serialized
    def discover_owned_lists(self):
        self.close()
        raise self._fault("unsupported-setup-read")

    def _identity(self):
        credential = self._credential
        assert credential is not None
        if (
            self._prior_identity is not None
            and self._prior_identity != (credential.subject, credential.tenant)
            or self._expected_subject is not None
            and self._expected_subject != credential.subject
        ):
            raise self._fault("prior-identity-mismatch")
        me = self._graph("/me", {"$select": "id"})
        if set(me) - {"id", "@odata.context"} or notes.principal_id(me.get("id")) != credential.subject:
            raise self._fault("principal-mismatch")
        notes._annotation(me)
        if credential.tenant != notes.PERSONAL_TENANT:
            org = self._graph("/organization", {"$select": "id"})
            rows = org.get("value")
            if (
                set(org) - {"value", "@odata.context"}
                or type(rows) is not list
                or len(rows) != 1
                or type(rows[0]) is not dict
                or set(rows[0]) != {"id"}
                or notes.principal_id(rows[0]["id"]) != credential.tenant
            ):
                raise self._fault("tenant-mismatch")
            notes._annotation(org)

    def _new_review(self, payload, state, *extra):
        payload = payload | {"review_id": secrets.token_urlsafe(24)}
        digest = _digest(payload)
        self._review = (payload, digest, _clock_value(self._monotonic) + MAX_REVIEW_SECONDS, *extra)
        self._state = state
        return json.loads(json.dumps(payload)) | {"digest": digest}

    def _confirmed(self, digest, state):
        self._check()
        if self._state != state or self._review is None:
            raise self._fault("review-unavailable")
        _, expected, deadline, *extra = self._review
        if (
            type(digest) is not str
            or not digest.isascii()
            or not hmac.compare_digest(digest, expected)
            or _clock_value(self._monotonic) >= deadline
        ):
            raise self._fault("review-changed-or-expired")
        self._review = None
        return deadline, extra

    @_serialized
    def initial(self):
        try:
            self._check()
            if self._state != "new":
                raise self._fault("not-new")
            return self._new_review(
                {
                    "account_id": self._account,
                    "expected_subject": self._expected_subject,
                    "tenant_id": self._client.tenant_id,
                    "client_id": self._client.client_id,
                    "scopes": list(READ_SCOPES),
                    "operations": list(self._operations),
                    "notebooks": list(self._notebooks),
                    "sections": [
                        {"notebook_id": item.notebook_id, "section_id": item.section_id}
                        for item in self._sections
                    ],
                    "replaces_revision": self._revision,
                    "metadata_retention": "transient-only",
                    "scope_covers_page_body": True,
                    "setup_reads_page_body": False,
                },
                "initial-review",
            )
        except BaseException:
            self.close()
            raise

    @_serialized
    def start(self, digest):
        try:
            self._confirmed(digest, "initial-review")
            self._state = "new"
            signed = super().start()
            credential = self._credential
            assert credential is not None
            return self._new_review(
                signed
                | {
                    "account_id": self._account,
                    "client_id": self._client.client_id,
                    "expires_at": credential.expires_at,
                    "operations": list(self._operations),
                    "replaces_revision": self._revision,
                    "metadata_retention": "transient-only",
                },
                "account-review",
            )
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm_account(self, digest):
        try:
            deadline, _ = self._confirmed(digest, "account-review")
            self._identity()
            self._check()
            if _clock_value(self._monotonic) >= deadline:
                raise self._fault("review-changed-or-expired")
            self._state = "signed-in"
            return {"account_confirmed": True}
        except BaseException:
            self.close()
            raise

    def _exact_metadata(self):
        self._identity()

        def read_notebook(identifier):
            return notes._notebook(
                self._graph(
                    "/me/onenote/notebooks/" + quote(identifier, safe=""), {"$select": notes.NOTEBOOK_FIELDS}
                ),
                identifier,
            )

        def read_section(binding):
            return notes._section(
                self._graph(
                    "/me/onenote/sections/" + quote(binding.section_id, safe=""),
                    {"$select": notes.SECTION_FIELDS, "$expand": notes.SECTION_EXPAND},
                ),
                binding.notebook_id,
                binding.section_id,
            )

        notebooks = [read_notebook(identifier) for identifier in self._notebooks]
        sections = [read_section(binding) for binding in self._sections]
        if [read_section(binding) for binding in self._sections] != sections or [
            read_notebook(identifier) for identifier in self._notebooks
        ] != notebooks:
            raise self._fault("selected-metadata-changed")
        self._identity()
        self._check()
        return notebooks, sections

    @_serialized
    def prepare(self):
        try:
            self._check()
            if self._state != "signed-in" or self._credential is None:
                raise self._fault("review-unavailable")
            notebooks, sections = self._exact_metadata()
            credential = self._credential
            return self._new_review(
                {
                    "account_id": self._account,
                    "client_id": self._client.client_id,
                    "subject": credential.subject,
                    "tenant_id": credential.tenant,
                    "scopes": list(READ_SCOPES),
                    "operations": list(self._operations),
                    "notebooks": [notes._projection(row) for row in notebooks],
                    "sections": [notes._projection(row) for row in sections],
                    "metadata_retention": "transient-only",
                    "expires_at": credential.expires_at,
                    "replaces_revision": self._revision,
                    "pages_retrieved": False,
                },
                "review",
                notebooks,
                sections,
            )
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm(self, digest):
        try:
            deadline, reviewed = self._confirmed(digest, "review")
            self._state = "confirming"
            notebooks, sections = self._exact_metadata()
            if [notebooks, sections] != reviewed:
                raise self._fault("selected-metadata-changed")
            self._check()
            if _clock_value(self._monotonic) >= deadline:
                raise self._fault("review-changed-or-expired")
            credential = self._credential
            assert credential is not None
            revision = self._manager.publish(
                self._account,
                expected_revision=self._revision,
                expected_epoch=self._admission,
                credentials={
                    "subject": credential.subject,
                    "tenant_id": credential.tenant,
                    "scopes": list(READ_SCOPES),
                    "notebooks": list(self._notebooks),
                    "sections": [
                        {"notebook_id": item.notebook_id, "section_id": item.section_id}
                        for item in self._sections
                    ],
                    "access_token": credential.access_token,
                    "expires_at": credential.expires_at,
                },
            )
            current = self._manager.load(self._account)
            if (
                type(current) is not notes.OneNoteGrant
                or current.revision != revision
                or revision != self._revision + 1
                or current.subject != credential.subject
                or current.tenant_id != credential.tenant
                or current.scopes != notes.SCOPES
                or current.notebooks != self._notebooks
                or current.sections != self._sections
                or current.expires_at != credential.expires_at
                or not self._store.read_connection_current(
                    notes.NAMESPACE, self._account, revision, current.account_epoch
                )
            ):
                raise self._fault("publication-unverified")
            self._state = "published"
            return {
                "connected": True,
                "revision": revision,
                "owner_selected_notebooks": len(self._notebooks),
                "owner_selected_sections": len(self._sections),
                "identity_owned_metadata_verified": True,
                "provider_page_read_verified": False,
                "provider_metadata_persisted": False,
            }
        finally:
            self.close()


def main(argv=None):
    print(
        "OneNote setup is not enabled: verified transient host, Microsoft app and applicable policy are required.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
