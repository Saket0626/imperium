"""Owner-local explicit Google Sheets admission, not an assistant tool."""

import argparse
from dataclasses import dataclass
import math
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote

from .contracts import ProviderError
from .google import USERINFO_URL, _EMAIL
from .google_sheets_connection import SheetsConnectionStore
from .google_sheets_oauth import (
    TokenCandidate,
    await_consent,
    exchange,
    load_client,
    assert_classroom_peer_config,
)
from .google_sheets_provider import (
    NAMESPACE,
    SCOPES,
    API,
    METADATA_FIELDS,
    SheetsGrant,
    GoogleSheetsConnector,
    _ACCOUNT,
    _SUBJECT,
    _TOKEN,
    _metadata,
    admitted_ids,
    METADATA,
    RANGE_READ,
)
from .store import Store
from .supervision import RuntimeLock


REVIEW_SECONDS = 180.0
VERIFY_SECONDS = 90.0


@dataclass(frozen=True)
class InitialReview:
    account_id: str
    expected_email: str
    spreadsheet_ids: tuple[str, ...]
    scopes: tuple[str, ...]
    operations: tuple[str, ...]
    replaces_existing: bool


@dataclass(frozen=True)
class AdmissionReview:
    account_id: str
    verified_email: str
    verified_subject: str
    spreadsheet_ids: tuple[str, ...]
    expires_at: float
    replaces_existing: bool


def _owner(store, account_id):
    try:
        if type(account_id) is not str or not _ACCOUNT.fullmatch(account_id):
            raise ValueError()
        account = store.account(account_id)
        if (
            account.get("enabled") not in (True, 1)
            or account.get("provisioned") not in (True, 1)
            or account.get("sms_provider") in (None, "local")
            or type(account.get("epoch")) is not int
            or account["epoch"] < 0
        ):
            raise ValueError()
        return account
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise ProviderError("sheets-setup-owner-unavailable") from None


def _verify(
    candidate,
    account,
    revision,
    epoch,
    ids,
    email,
    authorized,
    *,
    subject=None,
    session=None,
    clock=time.time,
    monotonic=time.monotonic,
):
    """Read verified UserInfo + exact metadata only; never ingest cell values."""
    grant = SheetsGrant(
        NAMESPACE,
        account,
        subject or "identity-pending",
        revision + 1,
        epoch,
        SCOPES,
        ids,
        candidate.access_token,
        candidate.expires_at,
    )
    connector = GoogleSheetsConnector(
        account,
        grant.subject,
        grant.revision,
        epoch,
        lambda owner: grant if owner == account else None,
        session=session,
        clock=clock,
        monotonic=monotonic,
    )
    deadline = monotonic() + VERIFY_SECONDS

    def identity():
        value, _ = connector._get(USERINFO_URL, {}, ids[0], grant, authorized, deadline)
        actual, returned_email = value.get("sub"), value.get("email")
        if (
            type(actual) is not str
            or not _SUBJECT.fullmatch(actual)
            or value.get("email_verified") is not True
            or type(returned_email) is not str
            or len(returned_email) > 254
            or not _EMAIL.fullmatch(returned_email)
            or returned_email.casefold() != email.casefold()
            or subject is not None
            and actual != subject
        ):
            raise ProviderError("sheets-setup-identity-mismatch")
        return actual, returned_email

    try:
        initial = identity()
        for selected in ids:
            value, _ = connector._get(
                API + "/" + quote(selected, safe=""),
                {"fields": METADATA_FIELDS, "includeGridData": "false"},
                selected,
                grant,
                authorized,
                deadline,
            )
            _metadata(value, selected)
        final = identity()
        if initial != final:
            raise ProviderError("sheets-setup-identity-mismatch")
        connector._checkpoint(ids[0], authorized, deadline, grant)
        return final
    finally:
        connector.close()


def setup_owner_sheets(
    store,
    manager,
    account_id,
    client_secrets_file,
    spreadsheet_ids,
    expected_email,
    *,
    confirm_initial,
    confirm_admission,
    operations=(METADATA, RANGE_READ),
    replace_existing=False,
    consent=await_consent,
    token_exchange=exchange,
    verify_client=None,
    session=None,
    monotonic=time.monotonic,
):
    """Trusted local host, explicit consent and two reviews, bounded CAS publish.

    The separate namespace must already be registered by the shared runtime;
    until then the absent admission epoch fails before any browser opens.
    """
    if (
        type(manager) is not SheetsConnectionStore
        or manager.namespace != NAMESPACE
        or (verify_client is not None and not callable(verify_client))
        or type(replace_existing) is not bool
        or type(expected_email) is not str
        or len(expected_email) > 254
        or not _EMAIL.fullmatch(expected_email)
        or type(spreadsheet_ids) not in (list, tuple)
        or type(operations) not in (list, tuple)
        or not operations
        or any(type(name) is not str or name not in {METADATA, RANGE_READ} for name in operations)
        or len(operations) != len(set(operations))
    ):
        raise ProviderError("sheets-setup-arguments-invalid")
    ids = tuple(sorted(admitted_ids(tuple(spreadsheet_ids))))
    state = Path(store.path).resolve().parent
    if Path(
        store.path
    ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "google-sheets" / (
        NAMESPACE + ".sqlite3"
    ):
        raise ProviderError("sheets-setup-store-mismatch")
    lock = RuntimeLock(state / "runtime/worker.lock")
    if not lock.claim():
        raise ProviderError("sheets-setup-owner-worker-active")
    try:
        account = _owner(store, account_id)
        owner_epoch = account["epoch"]
        status = manager.status(account_id)
        revision = manager.revision(account_id)
        epoch = store.read_admission_epoch(NAMESPACE, account_id)
        if (
            status.get("reason")
            not in {"not-connected", "connected", "revoked", "expired", "owner-epoch-changed"}
            or type(epoch) is not int
            or epoch < 0
            or type(revision) is not int
            or not 0 <= revision < 2**63 - 1
        ):
            raise ProviderError("sheets-setup-connection-unavailable")
        with store.read_db() as db:
            mirror = Store._read_connection(db, NAMESPACE, account_id)
        if (mirror["revision"] if mirror else 0) != revision:
            raise ProviderError("sheets-setup-connection-unavailable")
        existing = status.get("connected") is True
        replacing = status.get("reason") in {"connected", "expired", "owner-epoch-changed"}
        if existing and not store.read_connection_current(NAMESPACE, account_id, revision, epoch):
            raise ProviderError("sheets-setup-connection-unavailable")
        if replacing and not replace_existing:
            raise ProviderError("sheets-setup-explicit-replacement-required")
        previous = manager.load(account_id) if existing else None
        if existing and previous is None:
            raise ProviderError("sheets-setup-connection-unavailable")

        def current():
            try:
                return (
                    _owner(store, account_id)["epoch"] == owner_epoch
                    and store.read_admission_epoch(NAMESPACE, account_id) == epoch
                    and manager.revision(account_id) == revision
                )
            except (ProviderError, OSError, ValueError):
                return False

        client = load_client(client_secrets_file)
        if verify_client is not None:
            verify_client(client)
        if (
            confirm_initial(
                InitialReview(
                    account_id,
                    expected_email,
                    ids,
                    tuple(sorted(SCOPES)),
                    tuple(sorted(operations)),
                    replacing,
                )
            )
            is not True
        ):
            raise ProviderError("sheets-setup-cancelled")
        if not current():
            raise ProviderError("sheets-setup-connection-changed")
        proof = consent(client, expected_email)
        if not current():
            raise ProviderError("sheets-setup-connection-changed")
        candidate = token_exchange(client, proof, session=session, clock=store.clock, monotonic=monotonic)
        proof = None
        now = store.clock()
        if (
            type(candidate) is not TokenCandidate
            or type(candidate.scopes) is not frozenset
            or candidate.scopes != SCOPES
            or type(candidate.access_token) is not str
            or not 1 <= len(candidate.access_token) <= 4096
            or not _TOKEN.fullmatch(candidate.access_token)
            or type(candidate.expires_at) not in (int, float)
            or not math.isfinite(candidate.expires_at)
            or candidate.expires_at <= now
            or not current()
        ):
            raise ProviderError("sheets-setup-token-unavailable")
        subject, verified_email = _verify(
            candidate,
            account_id,
            revision,
            epoch,
            ids,
            expected_email,
            current,
            subject=previous.subject if previous else None,
            session=session,
            clock=store.clock,
            monotonic=monotonic,
        )
        deadline = monotonic() + REVIEW_SECONDS
        if (
            confirm_admission(
                AdmissionReview(account_id, verified_email, subject, ids, candidate.expires_at, replacing)
            )
            is not True
        ):
            raise ProviderError("sheets-setup-cancelled-after-consent")

        def final_current():
            return current() and monotonic() < deadline and store.clock() < candidate.expires_at

        if not final_current():
            raise ProviderError("sheets-setup-connection-changed")
        _verify(
            candidate,
            account_id,
            revision,
            epoch,
            ids,
            expected_email,
            final_current,
            subject=subject,
            session=session,
            clock=store.clock,
            monotonic=monotonic,
        )
        if not final_current():
            raise ProviderError("sheets-setup-connection-changed")
        published = manager.publish(
            account_id,
            expected_revision=revision,
            expected_epoch=epoch,
            credentials={
                "subject": subject,
                "scopes": sorted(SCOPES),
                "spreadsheet_ids": list(ids),
                "access_token": candidate.access_token,
                "expires_at": candidate.expires_at,
            },
        )
        bound = manager.load(account_id)
        if (
            type(bound) is not SheetsGrant
            or bound.revision != published
            or bound.revision != revision + 1
            or bound.subject != subject
            or bound.spreadsheet_ids != ids
            or bound.scopes != SCOPES
            or not store.read_connection_current(NAMESPACE, account_id, bound.revision, bound.account_epoch)
        ):
            raise ProviderError("sheets-setup-publication-unverified")
        return {
            "connected": True,
            "revision": bound.revision,
            "spreadsheet_count": len(ids),
            "expires_at": bound.expires_at,
            "identity_and_file_metadata_verified": True,
            "provider_cell_read_verified": False,
        }
    finally:
        lock.close()


def _confirm_initial(review):
    print("VANCE | Google Sheets connection")
    print("Local owner:", review.account_id)
    print("Intended Google email:", review.expected_email)
    print("Exact selected spreadsheet IDs:", *review.spreadsheet_ids, sep="\n  ")
    print("Separate requested scopes:", *review.scopes, sep="\n  ")
    print("Locally configured read operations:", *review.operations, sep="\n  ")
    print("Google's read scope can access spreadsheet files; VANCE's explicit allowlist is narrower.")
    print(
        "Use the intended dedicated desktop client and decline unexpected permissions. No offline refresh access."
    )
    if review.replaces_existing:
        print("Saving will replace the existing local Sheets read authorization.")
    return input("Type READ ONLY to open Google consent, or anything else to cancel: ").strip() == "READ ONLY"


def _confirm_admission(review):
    from .store import utc

    print("Verified Google email:", review.verified_email)
    print("Verified Google subject:", review.verified_subject)
    print("Exact admitted spreadsheet IDs:", *review.spreadsheet_ids, sep="\n  ")
    print("Authorization expires:", utc(review.expires_at))
    print("Only file metadata was checked; no cell contents retrieved. Confirm the account and exact files.")
    return (
        input("Type CONNECT to save this exact local grant, or anything else to cancel: ").strip()
        == "CONNECT"
    )


def main(argv=None):
    from .config import read_config, build_sheets_services

    parser = argparse.ArgumentParser(description="Explicit owner-local Google Sheets PKCE read admission.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument("--spreadsheet-id", action="append", required=True)
    parser.add_argument("--expected-email", required=True)
    parser.add_argument("--replace-existing", action="store_true")
    args = parser.parse_args(argv)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Sheets setup requires a private interactive owner-local terminal.", file=sys.stderr)
        return 1
    try:
        config = read_config(args.config)
        profile = config.get("google_sheets")
        if (
            type(profile) is not dict
            or profile.get("enabled") is not True
            or type(profile.get("operations")) is not list
            or not profile["operations"]
            or any(
                type(name) is not str or name not in {METADATA, RANGE_READ} for name in profile["operations"]
            )
            or len(profile["operations"]) != len(set(profile["operations"]))
            or not re.fullmatch(
                r"VANCE_GOOGLE_SHEETS_[A-Z0-9_]*ENCRYPTION_KEY", profile.get("encryption_key_env", "")
            )
        ):
            raise ProviderError("sheets-setup-profile-unavailable")
        client = Path(profile["client_secrets_file"])
        if not client.is_absolute():
            raise ProviderError("sheets-oauth-client-invalid")
        for peer in (
            "google",
            "google_workspace",
            "google_contacts",
            "google_tasks",
            "google_slides",
            "google_classroom",
            "google_forms",
            "google_chat",
        ):
            other = config.get(peer, {}).get("client_secrets_file")
            if other and (args.config.resolve().parent / Path(other)).resolve() == client.resolve():
                raise ProviderError("sheets-setup-client-not-independent")
        assert_classroom_peer_config(config, "google_sheets")
        path = Path(config["state_directory"]) / "pilot.sqlite3"
        if not path.is_file():
            raise ProviderError("sheets-setup-owner-store-unavailable")
        store = Store(path)
        manager, _, offered = build_sheets_services(config, store)
        if manager is None or set(offered) != set(profile["operations"]):
            raise ProviderError("sheets-setup-profile-unavailable")
        peer_check = {}
        if any(
            config.get(peer) is not None
            for peer in ("google_classroom", "google_forms", "google_chat", "google_tasks_create")
        ):

            def verify_client(desktop):
                assert_classroom_peer_config(config, "google_sheets", own_client_id=desktop.client_id)

            peer_check["verify_client"] = verify_client
        result = setup_owner_sheets(
            store,
            manager,
            args.account,
            client,
            args.spreadsheet_id,
            args.expected_email,
            confirm_initial=_confirm_initial,
            confirm_admission=_confirm_admission,
            operations=tuple(offered),
            replace_existing=args.replace_existing,
            **peer_check,
        )
    except (EOFError, KeyboardInterrupt):
        print(
            "Sheets setup cancelled. Google consent may exist independently of local admission.",
            file=sys.stderr,
        )
        return 1
    except ProviderError as error:
        code = (
            error.code
            if type(error.code) is str
            and re.fullmatch(r"(?:sheets|read-grant|permission)-[a-z0-9-]{1,100}", error.code)
            else "sheets-setup-unverified"
        )
        print("Sheets setup not confirmed:", code, file=sys.stderr)
        print(
            "Google authorization may exist independently of local publication; inspect your Google account before retrying.",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        print("Sheets setup configuration unavailable or invalid.", file=sys.stderr)
        return 1
    print(f"Saved local Sheets read authorization for {result['spreadsheet_count']} exact spreadsheet(s).")
    print(
        "Identity and file metadata verified; entered cell values and handset delivery remain separate tests."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
