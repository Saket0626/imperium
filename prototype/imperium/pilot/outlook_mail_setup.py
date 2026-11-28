"""Explicit owner-local Outlook basic-mail consent and exact folder admission.

All setup reads are fixed account/tenant or folder metadata requests. No message
requests, task/model capability, refresh, remote write, or background process.
"""

import hmac
import json
from pathlib import Path
import re
import secrets
from urllib.parse import quote

from . import outlook_mail_provider as outlook
from .microsoft_todo_setup import (
    MAX_REVIEW_SECONDS,
    PublicClient,
    _MicrosoftReadSetup,
    _clock_value,
    _digest,
    _existing_owner,
    _fault,
    _serialized,
)
from .outlook_mail_connection import OutlookMailConnectionStore

DISCOVERY_LIMIT = 20
READ_SCOPES = tuple(sorted(outlook.SCOPES))
REDIRECT_REGISTRATION = "http://localhost/vance-outlook-mail"


def _identity_fields(folder):
    return {key: folder[key] for key in ("folder_id", "display_name", "parent_folder_id", "is_hidden")}


def _client_config(config, client):
    own, peer = config.get("outlook_mail", {}), config.get("microsoft_todo", {})
    if (
        type(client) is not PublicClient
        or client.profile != "outlook-mail"
        or own.get("client_id") is None
        or outlook.principal_id(own["client_id"]) != client.client_id
        or peer.get("enabled")
        and peer.get("client_id") is None
        or peer.get("client_id") is not None
        and outlook.principal_id(peer["client_id"]) == client.client_id
    ):
        raise _fault("client-configuration", "outlook-mail")


class OutlookMailSetup(_MicrosoftReadSetup):
    """One signed Microsoft consent followed by one exact local admission review."""

    _PROFILE = "outlook-mail"
    _NAMESPACE = outlook.NAMESPACE
    _MANAGER = OutlookMailConnectionStore

    def __init__(self, store, manager, account_id, client, *, replace_existing=False, **kwargs):
        super().__init__(store, manager, account_id, client, **kwargs)
        try:
            if type(replace_existing) is not bool or self._revision > 0 and not replace_existing:
                raise self._fault("explicit-replacement-required")
            prior = manager.load(account_id)
            # Preserve identity on replacement of a still-current live grant.
            self._prior_identity = (prior.subject, prior.tenant_id) if prior is not None else None
            self._check()
        except BaseException:
            self.close()
            raise

    def _identity(self):
        assert self._credential is not None
        credential = self._credential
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

    @_serialized
    def discover_folders(self):
        """Explicit one-page root-folder metadata picker; continuation never followed."""
        if self._state != "signed-in" or self._discovery is not None:
            raise self._fault("discovery-unavailable")
        try:
            self._identity()
            page = self._graph(
                "/me/mailFolders",
                {
                    "$select": outlook.FOLDER_FIELDS,
                    "$top": str(DISCOVERY_LIMIT),
                    "includeHiddenFolders": "false",
                },
            )
            if (
                set(page) - {"value", "@odata.context", "@odata.nextLink"}
                or type(page.get("value")) is not list
                or len(page["value"]) > DISCOVERY_LIMIT
            ):
                raise self._fault("discovery-invalid")
            outlook._annotation(page)
            if "@odata.nextLink" in page:
                # Never interpret or retain continuation as an egress target.
                outlook._text(page["@odata.nextLink"], 4096)
            seen, selected, excluded = set(), {}, 0
            for row in page["value"]:
                if type(row) is not dict:
                    raise self._fault("discovery-invalid")
                identifier = outlook.folder_id(row.get("id"))
                if identifier in seen:
                    raise self._fault("discovery-invalid")
                seen.add(identifier)
                if (
                    row.get("isHidden") is True
                    or row.get("@odata.type") == "#microsoft.graph.mailSearchFolder"
                ):
                    excluded += 1
                    continue
                folder = _identity_fields(outlook._folder(row, identifier))
                selected[identifier] = folder
            self._identity()
            self._check()
            self._discovery = selected
            return {
                "folders": json.loads(json.dumps(list(selected.values()))),
                "single_root_page": True,
                "continuation_reported": "@odata.nextLink" in page,
                "excluded_hidden_or_search": excluded,
            }
        except BaseException:
            self.close()
            raise

    def _exact_metadata(self, ids):
        self._identity()
        rows = []
        for identifier in ids:
            value = self._graph(
                "/me/mailFolders/" + quote(identifier, safe=""), {"$select": outlook.FOLDER_FIELDS}
            )
            rows.append(_identity_fields(outlook._folder(value, identifier)))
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
            ids = tuple(sorted(outlook.admitted_folders(tuple(selected_ids))))
            if self._discovery is not None and not set(ids) <= self._discovery.keys():
                raise self._fault("selection-invalid")
            rows = self._exact_metadata(ids)
            if self._discovery is not None and any(self._discovery[row["folder_id"]] != row for row in rows):
                raise self._fault("selected-folder-changed")
            payload = {
                "account_id": self._account,
                "subject": self._credential.subject,
                "tenant_id": self._credential.tenant,
                "client_id": self._client.client_id,
                "scopes": list(READ_SCOPES),
                "folders": rows,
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
            if self._exact_metadata(ids) != payload["folders"]:
                raise self._fault("selected-folder-changed")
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
                    "folder_ids": list(ids),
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
                or current.folder_ids != ids
                or not self._store.read_connection_current(
                    outlook.NAMESPACE, self._account, revision, current.account_epoch
                )
            ):
                raise self._fault("publication-unverified")
            self._state = "published"
            return {
                "connected": True,
                "revision": revision,
                "admitted_folders": len(ids),
                "provider_message_read_verified": False,
            }
        finally:
            self.close()


def interactive_setup(config_path, account, client, *, discover, replace_existing, read, write, tty):
    from .config import build_outlook_mail_services, read_config
    from .store import Store
    from .supervision import RuntimeLock

    if tty is not True or type(discover) is not bool or type(replace_existing) is not bool:
        raise _fault("private-terminal-required", "outlook-mail")
    config = read_config(config_path)
    _client_config(config, client)
    state = Path(config["state_directory"]).resolve()
    database = state / "pilot.sqlite3"
    _existing_owner(database, account)
    guard = RuntimeLock(state / "runtime/worker.lock")
    try:
        if not guard.claim():
            raise _fault("owner-worker-active", "outlook-mail")
        _existing_owner(database, account)
        store = Store(database)
        manager, _, capabilities = build_outlook_mail_services(config, store)
        if manager is None or not capabilities:
            raise _fault("configuration-unavailable", "outlook-mail")
        cancelled = {"connected": False, "cancelled": True}
        if not discover:
            answer = read("Enter exact folder IDs separated by spaces (blank cancels): ").split()
            if not answer:
                return cancelled
            ids = tuple(sorted(outlook.admitted_folders(tuple(answer))))
        with OutlookMailSetup(store, manager, account, client, replace_existing=replace_existing) as pending:
            write(
                "Sign in for independent delegated User.Read and Mail.ReadBasic. Setup reads folder metadata only; no messages, writes or automatic refresh."
            )
            if read("Type READ ONLY to start Microsoft sign-in: ") != "READ ONLY":
                return cancelled
            pending.start()
            if discover:
                if (
                    read("Type LIST FOLDERS to read one bounded root folder metadata page: ")
                    != "LIST FOLDERS"
                ):
                    return cancelled
                found = pending.discover_folders()
                rows = found["folders"]
                write(
                    "Only this one root page is shown, not a complete mailbox inventory. Nested, hidden and search folders are not enumerated."
                )
                for index, row in enumerate(rows, 1):
                    write(f"{index}. " + json.dumps(row, ensure_ascii=True))
                if not rows:
                    return cancelled
                answer = read("Choose exact folder numbers separated by spaces (blank cancels): ").split()
                if not answer:
                    return cancelled
                if (
                    len(answer) > outlook.MAX_FOLDERS
                    or len(set(answer)) != len(answer)
                    or any(not re.fullmatch(r"[1-9][0-9]?", item) or int(item) > len(rows) for item in answer)
                ):
                    raise _fault("selection-invalid", "outlook-mail")
                ids = tuple(rows[int(item) - 1]["folder_id"] for item in answer)
            review = pending.prepare(ids)
            write(
                "Review exact account, signed client/principal/tenant, folder IDs and names, scopes, expiry and replacement revision."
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
        description="Private owner-local Outlook basic-mail setup (no message read or write)."
    )
    parser.add_argument("--owner-config", required=True)
    parser.add_argument("--owner-account", required=True)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--replace-existing", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--discover-folders", action="store_true")
    mode.add_argument("--exact-folder-ids", action="store_true")
    args = parser.parse_args(argv)
    try:
        client = PublicClient(
            args.client_id,
            outlook.PERSONAL_TENANT if args.tenant_id == "consumer" else args.tenant_id,
            "outlook-mail",
        )
        result = interactive_setup(
            args.owner_config,
            args.owner_account,
            client,
            discover=args.discover_folders,
            replace_existing=args.replace_existing,
            read=input,
            write=print,
            tty=sys.stdin.isatty() and sys.stdout.isatty(),
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    except (KeyboardInterrupt, EOFError, Exception):
        print(
            "Outlook setup not verified. Check saved local authorization before starting a fresh sign-in.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
