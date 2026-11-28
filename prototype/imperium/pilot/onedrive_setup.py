"""Owner-local Microsoft delegated OneDrive exact preexisting drive/item metadata admission.

No drive provisioning, folder traversal, content, writes, refresh, or live acquisition
outside the explicitly owner-initiated private terminal.
"""

import hmac
import json
from pathlib import Path
import re
import secrets
from urllib.parse import quote

from . import onedrive_provider as onedrive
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
from .onedrive_connection import OneDriveConnectionStore

READ_SCOPES = tuple(sorted(onedrive.SCOPES))
REDIRECT_REGISTRATION = "http://localhost/vance-onedrive"


def _item_ids(values):
    if type(values) not in (tuple, list) or not 1 <= len(values) <= onedrive.MAX_ITEMS:
        raise _fault("selection-invalid", "onedrive")
    ids = tuple(sorted(onedrive.opaque_id(value, argument=True) for value in values))
    if len(ids) != len(set(ids)):
        raise _fault("selection-invalid", "onedrive")
    return ids


def _client_config(config, client):
    _independent_setup_config(config, client, "onedrive")
    own = config["onedrive"]
    ref = own.get("encryption_key_env")
    if (
        type(ref) is not str
        or len(ref) > 102
        or not re.fullmatch(r"VANCE_ONEDRIVE_[A-Z0-9_]*ENCRYPTION_KEY", ref)
        or own.get("enabled") is not True
        or any(
            key in own
            for key in ("token", "access_token", "refresh_token", "client_secret", "encryption_key")
        )
    ):
        raise _fault("key-configuration", "onedrive")
    drive_id = onedrive.opaque_id(own.get("expected_drive_id"), argument=True)
    expected_subject = own.get("expected_subject")
    if expected_subject is not None:
        expected_subject = onedrive.principal_id(expected_subject)
    operations = own.get("operations")
    if (
        type(operations) is not list
        or not operations
        or any(type(item) is not str or item not in onedrive.CAPABILITIES for item in operations)
        or len(operations) != len(set(operations))
    ):
        raise _fault("configuration-unavailable", "onedrive")
    return drive_id, expected_subject, tuple(sorted(operations))


class OneDriveSetup(_MicrosoftReadSetup):
    """One signed user OAuth consent and two fresh, explicit local reviews."""

    _PROFILE = "onedrive"
    _NAMESPACE = onedrive.NAMESPACE
    _MANAGER = OneDriveConnectionStore

    def __init__(
        self,
        store,
        manager,
        account_id,
        client,
        *,
        expected_drive_id,
        expected_subject=None,
        replace_existing=False,
        operations=(onedrive.ITEM_GET, onedrive.FOLDER_LIST),
        **kwargs,
    ):
        super().__init__(store, manager, account_id, client, **kwargs)
        try:
            if (
                type(manager) is not OneDriveConnectionStore
                or type(operations) not in (tuple, list)
                or not operations
                or any(type(item) is not str or item not in onedrive.CAPABILITIES for item in operations)
                or len(set(operations)) != len(operations)
            ):
                raise self._fault("configuration-unavailable")
            self._operations = tuple(sorted(operations))
            self._drive_id = onedrive.opaque_id(expected_drive_id, argument=True)
            self._expected_subject = (
                onedrive.principal_id(expected_subject) if expected_subject is not None else None
            )
            state = Path(store.path).resolve().parent
            if Path(
                store.path
            ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "onedrive" / (
                onedrive.NAMESPACE + ".sqlite3"
            ):
                raise self._fault("owner-store-mismatch")
            from .store import Store

            with store.read_db() as db:
                mirror = Store._read_connection(db, onedrive.NAMESPACE, account_id)
            status = manager.status(account_id)
            if (mirror["revision"] if mirror else 0) != self._revision or status.get("reason") not in {
                "not-connected",
                "connected",
                "expired",
                "owner-epoch-changed",
                "revoked",
            }:
                raise self._fault("connection-unavailable")
            if type(replace_existing) is not bool or self._revision > 0 and not replace_existing:
                raise self._fault("explicit-replacement-required")
            prior = manager.load(account_id)
            if prior is not None and not store.read_connection_current(
                onedrive.NAMESPACE, account_id, prior.revision, prior.account_epoch
            ):
                raise self._fault("connection-unavailable")
            if status.get("connected") is True and prior is None:
                raise self._fault("connection-unavailable")
            self._prior_identity = (prior.subject, prior.tenant_id) if prior is not None else None
            if prior is not None and (
                prior.drive_id != self._drive_id
                or client.tenant_id != prior.tenant_id
                or self._expected_subject is not None
                and self._expected_subject != prior.subject
            ):
                raise self._fault("prior-identity-or-drive-mismatch")
            self._check()
        except BaseException:
            self.close()
            raise

    def _snapshot(self):
        result = super()._snapshot()
        if self._store.account(self._account).get("sms_provider") in (None, "local"):
            raise self._fault("owner-unavailable")
        return result

    def _identity(self):
        credential = self._credential
        assert credential is not None
        if (
            self._prior_identity is not None
            and self._prior_identity != (credential.subject, credential.tenant)
            or self._expected_subject is not None
            and self._expected_subject != credential.subject
        ):
            raise self._fault("prior-identity-or-drive-mismatch")
        me = self._graph("/me", {"$select": "id"})
        if set(me) - {"id", "@odata.context"} or onedrive.principal_id(me.get("id")) != credential.subject:
            raise self._fault("principal-mismatch")
        onedrive._annotation(me)
        if credential.tenant != onedrive.PERSONAL_TENANT:
            org = self._graph("/organization", {"$select": "id"})
            rows = org.get("value")
            if (
                set(org) - {"value", "@odata.context"}
                or type(rows) is not list
                or len(rows) != 1
                or type(rows[0]) is not dict
                or set(rows[0]) != {"id"}
                or onedrive.principal_id(rows[0]["id"]) != credential.tenant
            ):
                raise self._fault("tenant-mismatch")
            onedrive._annotation(org)

    @_serialized
    def start(self):
        try:
            signed = super().start()
            self._check()
            credential = self._credential
            assert credential is not None
            payload = signed | {
                "account_id": self._account,
                "client_id": self._client.client_id,
                "expected_drive_id": self._drive_id,
                "operations": list(self._operations),
                "expires_at": credential.expires_at,
                "replaces_revision": self._revision,
                "review_id": secrets.token_urlsafe(24),
            }
            digest = _digest(payload)
            self._review = (payload, digest, _clock_value(self._monotonic) + MAX_REVIEW_SECONDS)
            self._state = "account-review"
            return json.loads(json.dumps(payload)) | {"digest": digest}
        except BaseException:
            self.close()
            raise

    @_serialized
    def confirm_account(self, digest):
        if self._state != "account-review" or self._review is None or self._credential is None:
            raise self._fault("account-review-unavailable")
        try:
            self._check()
            _, expected, deadline = self._review
            if (
                type(digest) is not str
                or not digest.isascii()
                or not hmac.compare_digest(digest, expected)
                or _clock_value(self._monotonic) >= deadline
            ):
                raise self._fault("review-changed-or-expired")
            self._identity()
            self._check()
            if _clock_value(self._monotonic) >= deadline:
                raise self._fault("review-changed-or-expired")
            self._review = None
            self._state = "signed-in"
            return {"account_confirmed": True}
        except BaseException:
            self.close()
            raise

    def _exact_metadata(self, ids):
        credential = self._credential
        assert credential is not None
        self._identity()
        path = "/drives/" + quote(self._drive_id, safe="")

        def read_drive():
            raw = self._graph(path, {"$select": onedrive.DRIVE_FIELDS})
            return onedrive._drive(raw, self._drive_id, credential.subject, credential.tenant)

        drive = read_drive()
        rows = []
        for identifier in ids:
            raw = self._graph(
                path + "/items/" + quote(identifier, safe=""), {"$select": onedrive.ITEM_FIELDS}
            )
            rows.append(onedrive._item(raw, self._drive_id, credential.tenant, selected=identifier))
        if read_drive() != drive:
            raise self._fault("drive-owner-changed")
        self._identity()
        self._check()
        return drive, rows

    @_serialized
    def prepare(self, selected_ids):
        if self._state != "signed-in" or self._credential is None:
            raise self._fault("review-unavailable")
        try:
            self._check()
            ids = _item_ids(selected_ids)
            drive, rows = self._exact_metadata(ids)
            credential = self._credential
            payload = {
                "account_id": self._account,
                "client_id": self._client.client_id,
                "subject": credential.subject,
                "tenant_id": credential.tenant,
                "drive": drive,
                "scopes": list(READ_SCOPES),
                "operations": list(self._operations),
                "items": [onedrive._project_item(row) for row in rows],
                "expires_at": credential.expires_at,
                "replaces_revision": self._revision,
                "review_id": secrets.token_urlsafe(24),
            }
            digest = _digest(payload)
            self._review = (
                payload,
                digest,
                _clock_value(self._monotonic) + MAX_REVIEW_SECONDS,
                ids,
                drive,
                rows,
            )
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
            _, expected, deadline, ids, reviewed_drive, reviewed_rows = self._review
            if (
                type(digest) is not str
                or not digest.isascii()
                or not hmac.compare_digest(digest, expected)
                or _clock_value(self._monotonic) >= deadline
            ):
                raise self._fault("review-changed-or-expired")
            self._state = "confirming"
            self._review = None
            drive, rows = self._exact_metadata(ids)
            if drive != reviewed_drive or rows != reviewed_rows:
                raise self._fault("selected-item-changed")
            self._check()
            if _clock_value(self._monotonic) >= deadline:
                raise self._fault("review-changed-or-expired")
            credential = self._credential
            admitted = [onedrive.ItemBinding(row["item_id"], row["kind"]) for row in rows]
            revision = self._manager.publish(
                self._account,
                expected_revision=self._revision,
                expected_epoch=self._admission,
                credentials={
                    "subject": credential.subject,
                    "tenant_id": credential.tenant,
                    "drive_id": self._drive_id,
                    "scopes": list(READ_SCOPES),
                    "items": [{"item_id": row.item_id, "kind": row.kind} for row in admitted],
                    "access_token": credential.access_token,
                    "expires_at": credential.expires_at,
                },
            )
            current = self._manager.load(self._account)
            if (
                type(current) is not onedrive.OneDriveGrant
                or current.revision != revision
                or revision != self._revision + 1
                or current.subject != credential.subject
                or current.tenant_id != credential.tenant
                or current.drive_id != self._drive_id
                or current.scopes != onedrive.SCOPES
                or current.expires_at != credential.expires_at
                or current.items != tuple(admitted)
                or not self._store.read_connection_current(
                    onedrive.NAMESPACE, self._account, revision, current.account_epoch
                )
            ):
                raise self._fault("publication-unverified")
            self._state = "published"
            return {
                "connected": True,
                "revision": revision,
                "admitted_items": len(ids),
                "identity_owned_drive_and_item_metadata_verified": True,
                "provider_child_page_read_verified": False,
                "file_content_retrieved": False,
            }
        finally:
            self.close()


def interactive_setup(config_path, account, client, *, replace_existing, read, write, tty):
    from . import config as host_config
    from .store import Store
    from .supervision import RuntimeLock

    if tty is not True or type(replace_existing) is not bool:
        raise _fault("private-terminal-required", "onedrive")
    config = host_config.read_config(config_path)
    drive_id, subject, operations = _client_config(config, client)
    build_services = getattr(host_config, "build_onedrive_services", None)
    if not callable(build_services):
        raise _fault("configuration-unavailable", "onedrive")
    state = Path(config["state_directory"]).resolve()
    database = state / "pilot.sqlite3"
    _existing_owner(database, account)
    guard = RuntimeLock(state / "runtime/worker.lock")
    cancelled = {"connected": False, "cancelled": True}
    try:
        if not guard.claim():
            raise _fault("owner-worker-active", "onedrive")
        _existing_owner(database, account)
        store = Store(database)
        manager, _, capabilities = build_services(config, store)
        if manager is None or set(capabilities) != set(operations):
            raise _fault("configuration-unavailable", "onedrive")
        write(
            "Preconfigured exact existing drive ID (never auto-provision): "
            + json.dumps(drive_id, ensure_ascii=True)
        )
        answer = read(
            "Enter 1–20 exact item IDs from this existing drive, separated by spaces (blank cancels): "
        ).split()
        if not answer:
            return cancelled
        ids = _item_ids(answer)
        with OneDriveSetup(
            store,
            manager,
            account,
            client,
            expected_drive_id=drive_id,
            expected_subject=subject,
            replace_existing=replace_existing,
            operations=operations,
        ) as pending:
            write(
                "Independent delegated User.Read and Files.Read consent. Setup reads exact drive/item metadata only; no files, children, auto-provision or refresh. Configured read operations: "
                + ", ".join(operations)
            )
            if read("Type READ ONLY to start Microsoft sign-in: ") != "READ ONLY":
                return cancelled
            account_review = pending.start()
            write(
                "Review signed user/tenant, exact separate app and expected existing drive ID before any item metadata."
            )
            write(json.dumps(account_review, ensure_ascii=True, sort_keys=True, indent=2))
            phrase = "USE ACCOUNT " + account_review["digest"][:12]
            if (
                read(f"Type {phrase} to confirm this exact account and drive, or anything else to cancel: ")
                != phrase
            ):
                return cancelled
            pending.confirm_account(account_review["digest"])
            review = pending.prepare(ids)
            write(
                "Review exact verified drive ownership, selected item IDs, observed file/folder kinds, metadata, operations, expiry and replacement revision."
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
        description="Private owner-local OneDrive existing drive and exact item metadata setup (no content or provisioning)."
    )
    parser.add_argument("--owner-config", required=True)
    parser.add_argument("--owner-account", required=True)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--exact-item-ids", action="store_true", required=True)
    parser.add_argument("--replace-existing", action="store_true")
    args = parser.parse_args(argv)
    try:
        client = PublicClient(
            args.client_id,
            onedrive.PERSONAL_TENANT if args.tenant_id == "consumer" else args.tenant_id,
            "onedrive",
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
            "OneDrive setup not verified. Use only an existing owned drive with matching provider identity; check local authorization before a fresh sign-in.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
