"""Explicit owner-local Outlook contacts metadata consent and exact contact admission.

All setup reads are fixed account/tenant or exact admitted contact metadata.
No addresses, phone, notes, contact import, discovery, recipient authority,
refresh, remote write or background process.
"""

import hmac
import json
from pathlib import Path
import re
import secrets
from urllib.parse import quote

from . import outlook_contacts_provider as outlook
from .microsoft_todo_setup import (
    MAX_REVIEW_SECONDS,
    PublicClient,
    _MicrosoftReadSetup,
    _clock_value,
    _digest,
    _existing_owner,
    _fault,
    _independent_setup_config,
    _serialized,
)
from .outlook_contacts_connection import OutlookContactsConnectionStore

READ_SCOPES = tuple(sorted(outlook.SCOPES))
REDIRECT_REGISTRATION = "http://localhost/vance-outlook-contacts"


def _client_config(config, client):
    _independent_setup_config(config, client, "outlook-contacts")
    own = config["outlook_contacts"]
    ref = own.get("encryption_key_env")
    if (
        type(ref) is not str
        or len(ref) > 102
        or not re.fullmatch(r"VANCE_OUTLOOK_CONTACTS_[A-Z0-9_]*ENCRYPTION_KEY", ref)
        or own.get("enabled") is not True
        or own.get("metadata_retention") != outlook.RETENTION
        or own.get("operations") != [outlook.CONTACT_GET]
        or outlook.principal_id(own.get("tenant_id")) != client.tenant_id
        or any(
            key in own
            for key in ("token", "access_token", "refresh_token", "client_secret", "encryption_key")
        )
    ):
        raise _fault("configuration-unavailable", "outlook-contacts")
    return outlook.principal_id(own.get("expected_subject"))


class OutlookContactsSetup(_MicrosoftReadSetup):
    """One signed Microsoft consent followed by one exact local admission review."""

    _PROFILE = "outlook-contacts"
    _NAMESPACE = outlook.NAMESPACE
    _MANAGER = OutlookContactsConnectionStore

    def __init__(
        self,
        store,
        manager,
        account_id,
        client,
        *,
        replace_existing=False,
        expected_subject,
        operations=(outlook.CONTACT_GET,),
        **kwargs,
    ):
        self._scope_pin = None
        super().__init__(store, manager, account_id, client, **kwargs)
        try:
            if (
                type(manager) is not OutlookContactsConnectionStore
                or type(operations) not in (tuple, list)
                or not operations
                or any(type(item) is not str or item not in outlook.CAPABILITIES for item in operations)
                or len(set(operations)) != len(operations)
            ):
                raise self._fault("configuration-unavailable")
            self._operations = tuple(sorted(operations))
            self._expected_subject = outlook.principal_id(expected_subject)
            state = Path(store.path).resolve().parent
            if Path(
                store.path
            ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "outlook-contacts" / (
                outlook.NAMESPACE + ".sqlite3"
            ):
                raise self._fault("owner-store-mismatch")
            from .store import Store

            with store.read_db() as db:
                mirror = Store._read_connection(db, outlook.NAMESPACE, account_id)
            if (mirror["revision"] if mirror else 0) != self._revision or manager.status(account_id).get(
                "reason"
            ) not in {"not-connected", "connected", "expired", "owner-epoch-changed", "revoked"}:
                raise self._fault("connection-unavailable")
            if type(replace_existing) is not bool or self._revision > 0 and not replace_existing:
                raise self._fault("explicit-replacement-required")
            prior = manager.load(account_id)
            if prior is not None and not store.read_connection_current(
                outlook.NAMESPACE, account_id, prior.revision, prior.account_epoch
            ):
                raise self._fault("connection-unavailable")
            if manager.status(account_id).get("connected") is True and prior is None:
                raise self._fault("connection-unavailable")
            # Preserve identity on replacement of a still-current live grant.
            self._prior_identity = (prior.subject, prior.tenant_id) if prior is not None else None
            if prior is not None and self._prior_identity != (self._expected_subject, client.tenant_id):
                raise self._fault("prior-identity-mismatch")
            self._check()
        except BaseException:
            self.close()
            raise

    def _snapshot(self):
        value = super()._snapshot()
        if self._store.account(self._account).get("sms_provider") in (None, "local"):
            raise self._fault("owner-unavailable")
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
        return value

    def _identity(self):
        assert self._credential is not None
        credential = self._credential
        if credential.subject != self._expected_subject:
            raise self._fault("expected-principal-mismatch")
        if self._prior_identity is not None and self._prior_identity != (
            credential.subject,
            credential.tenant,
        ):
            raise self._fault("prior-identity-mismatch")
        me = self._graph("/me", {"$select": "id"})
        if set(me) - {"id", "@odata.context"} or outlook.principal_id(me.get("id")) != credential.subject:
            raise self._fault("principal-mismatch")
        outlook._annotation(me)
        if credential.tenant != outlook.PERSONAL_TENANT:
            org = self._graph("/organization", {"$select": "id"})
            rows = org.get("value")
            if (
                set(org) - {"value", "@odata.context"}
                or type(rows) is not list
                or len(rows) != 1
                or type(rows[0]) is not dict
                or set(rows[0]) != {"id"}
                or outlook.principal_id(rows[0]["id"]) != credential.tenant
            ):
                raise self._fault("tenant-mismatch")
            outlook._annotation(org)

    def _exact_metadata(self, ids):
        self._identity()
        rows = []
        for identifier in ids:
            value = self._graph(
                "/me/contacts/" + quote(identifier, safe=""), {"$select": outlook.CONTACT_FIELDS}
            )
            rows.append(outlook._contact(value, identifier))
        self._identity()
        self._check()
        return rows

    @_serialized
    def prepare(self, selected_ids):
        if self._state != "signed-in" or self._credential is None:
            raise self._fault("review-unavailable")
        try:
            self._check()
            if type(selected_ids) not in (tuple, list):
                raise self._fault("selection-invalid")
            ids = tuple(sorted(outlook.admitted_ids(tuple(selected_ids))))
            rows = self._exact_metadata(ids)
            payload = {
                "account_id": self._account,
                "subject": self._credential.subject,
                "tenant_id": self._credential.tenant,
                "client_id": self._client.client_id,
                "scopes": list(READ_SCOPES),
                "operations": list(self._operations),
                "contacts": rows,
                "expires_at": self._credential.expires_at,
                "replaces_revision": self._revision,
                "review_id": secrets.token_urlsafe(24),
            }
            digest = _digest(payload)
            self._review = (payload, digest, _clock_value(self._monotonic) + MAX_REVIEW_SECONDS, ids)
            self._state = "review"
            return json.loads(json.dumps(payload)) | {"digest": digest}
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm(self, digest):
        if self._state != "review" or self._review is None or self._credential is None:
            raise self._fault("review-unavailable")
        try:
            self._check()
            payload, expected, deadline, ids = self._review
            if (
                type(digest) is not str
                or not digest.isascii()
                or not hmac.compare_digest(digest, expected)
                or _clock_value(self._monotonic) >= deadline
            ):
                raise self._fault("review-changed-or-expired")
            self._state = "confirming"
            self._review = None
            if self._exact_metadata(ids) != payload["contacts"]:
                raise self._fault("selected-contact-changed")
            self._check()
            if _clock_value(self._monotonic) >= deadline:
                raise self._fault("review-changed-or-expired")
            credential = self._credential
            revision = self._manager.publish(
                self._account,
                expected_revision=self._revision,
                expected_epoch=self._admission,
                credentials={
                    "subject": credential.subject,
                    "tenant_id": credential.tenant,
                    "scopes": list(READ_SCOPES),
                    "contact_ids": list(ids),
                    "access_token": credential.access_token,
                    "expires_at": credential.expires_at,
                },
            )
            current = self._manager.load(self._account)
            if (
                current is None
                or current.revision != revision
                or current.subject != credential.subject
                or current.tenant_id != credential.tenant
                or current.scopes != outlook.SCOPES
                or current.expires_at != credential.expires_at
                or current.contact_ids != ids
                or not self._store.read_connection_current(
                    outlook.NAMESPACE, self._account, revision, current.account_epoch
                )
            ):
                raise self._fault("publication-unverified")
            self._state = "published"
            return {
                "connected": True,
                "revision": revision,
                "admitted_contacts": len(ids),
                "identity_and_contact_metadata_verified": True,
                "runtime_contact_read_verified": False,
            }
        finally:
            self.close()


def interactive_setup(config_path, account, client, *, replace_existing, read, write, tty):
    from . import config as host_config
    from .store import Store
    from .supervision import RuntimeLock
    from .google_tasks_create_setup import _no_reparse

    if tty is not True or type(replace_existing) is not bool:
        raise _fault("private-terminal-required", "outlook-contacts")
    _no_reparse(Path(config_path).absolute())
    config = host_config.read_config(config_path)
    expected_subject = _client_config(config, client)
    build_services = getattr(host_config, "build_outlook_contacts_services", None)
    if not callable(build_services):
        raise _fault("configuration-unavailable", "outlook-contacts")
    state = Path(config["state_directory"]).absolute()
    database = state / "pilot.sqlite3"
    _no_reparse(database)
    _existing_owner(database, account)
    guard = RuntimeLock(state / "runtime/worker.lock")
    try:
        if not guard.claim():
            raise _fault("owner-worker-active", "outlook-contacts")
        _existing_owner(database, account)
        store = Store(database)
        if (state / "outlook-contacts").exists():
            _no_reparse(state / "outlook-contacts")
        manager, _, capabilities = build_services(config, store)
        if manager is None or frozenset(capabilities) != frozenset(outlook.CAPABILITIES):
            raise _fault("configuration-unavailable", "outlook-contacts")
        cancelled = {"connected": False, "cancelled": True}
        answer = read("Enter exact immutable contact IDs separated by spaces (blank cancels): ").split()
        if not answer:
            return cancelled
        ids = tuple(sorted(outlook.admitted_ids(tuple(answer))))
        with OutlookContactsSetup(
            store,
            manager,
            account,
            client,
            replace_existing=replace_existing,
            expected_subject=expected_subject,
            operations=tuple(capabilities),
        ) as pending:
            write(
                "Separate delegated User.Read and Contacts.Read consent. The provider scope covers mailbox contacts; VANCE will read only the exact reviewed IDs and fixed metadata fields. No email, phone, notes, imports, recipient authority, writes or automatic refresh."
            )
            if read("Type READ ONLY to start Microsoft sign-in: ") != "READ ONLY":
                return cancelled
            pending.start()
            review = pending.prepare(ids)
            write(
                "Review exact account, signed client/principal/tenant, immutable contact IDs and basic metadata, scopes, expiry and replacement revision. These are contact records, not verified identities or recipients."
            )
            write(json.dumps(review, ensure_ascii=True, sort_keys=True, indent=2))
            phrase = "ADMIT " + review["digest"][:12]
            if (
                read(f"Type {phrase} to save the exact read-only local grant, or anything else to cancel: ")
                != phrase
            ):
                return cancelled
            return pending.confirm(review["digest"])
    finally:
        guard.close()


def main(argv=None):
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Private owner-local Outlook Contacts basic metadata setup (no address read, import or write)."
    )
    parser.add_argument("--owner-config", required=True)
    parser.add_argument("--owner-account", required=True)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--replace-existing", action="store_true")
    parser.add_argument("--exact-contact-ids", action="store_true", required=True)
    args = parser.parse_args(argv)
    try:
        client = PublicClient(
            args.client_id,
            outlook.PERSONAL_TENANT if args.tenant_id == "consumer" else args.tenant_id,
            "outlook-contacts",
        )
        result = interactive_setup(
            args.owner_config,
            args.owner_account,
            client,
            replace_existing=args.replace_existing,
            read=input,
            write=print,
            tty=sys.stdin.isatty() and sys.stdout.isatty(),
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    except (KeyboardInterrupt, EOFError, Exception):
        print(
            "Outlook Contacts setup not verified. Check saved local authorization before a fresh sign-in.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
