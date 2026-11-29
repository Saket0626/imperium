"""Explicit owner-local Google Contacts PKCE admission; not an assistant tool."""

import argparse
from dataclasses import dataclass, field
import math
from pathlib import Path
import re
import sys
import time

from .contracts import ProviderError
from .google import _EMAIL
from .google_contacts_connection import GoogleContactsConnectionStore
from .google_contacts_discovery import literal_name_query, pick_owner_contacts, _verified_setup_principal
from .google_contacts_provider import (
    NAMESPACE,
    SCOPES,
    CONTACT_GET,
    ContactBinding,
    ContactsGrant,
    GoogleContactsConnector,
    admitted_contacts,
    _ACCOUNT,
    _SUBJECT,
    _TOKEN,
    _metadata_projection,
)
from .google_sheets_oauth import (
    TokenCandidate,
    await_consent,
    exchange,
    load_client,
    assert_classroom_peer_config,
)
from .store import Store
from .supervision import RuntimeLock


REVIEW_SECONDS = 180.0
VERIFY_SECONDS = 90.0


@dataclass(frozen=True)
class InitialReview:
    account_id: str
    expected_email: str
    contacts: tuple[ContactBinding, ...]
    scopes: tuple[str, ...]
    operation: str
    replaces_existing: bool
    name_query: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class AdmissionReview:
    account_id: str
    verified_email: str
    verified_subject: str
    contacts: tuple[ContactBinding, ...]
    expires_at: float
    replaces_existing: bool


def _owner_epoch(store, account_id):
    try:
        account = store.account(account_id)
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
        raise ProviderError("contacts-setup-owner-unavailable") from None


def _verify(
    candidate,
    account_id,
    revision,
    epoch,
    bindings,
    expected_email,
    current,
    *,
    subject=None,
    session=None,
    clock=time.time,
    monotonic=time.monotonic,
):
    # Candidate exists only in memory. Neither phase reads any names, emails or phones.
    grant = ContactsGrant(
        NAMESPACE,
        account_id,
        subject or "identity-pending",
        revision + 1,
        epoch,
        SCOPES,
        bindings,
        candidate.access_token,
        candidate.expires_at,
    )
    connector = GoogleContactsConnector(
        account_id,
        grant.subject,
        grant.revision,
        epoch,
        lambda owner: grant if owner == account_id else None,
        session=session,
        clock=clock,
        monotonic=monotonic,
    )
    deadline = monotonic() + VERIFY_SECONDS
    selected = bindings[0].resource_name

    def identity():
        value, _ = connector._get("identity", selected, grant, current, deadline)
        actual, email = value.get("sub"), value.get("email")
        if (
            type(actual) is not str
            or not _SUBJECT.fullmatch(actual)
            or value.get("email_verified") is not True
            or type(email) is not str
            or len(email) > 254
            or not _EMAIL.fullmatch(email)
            or email.casefold() != expected_email.casefold()
            or (subject is not None and actual != subject)
        ):
            raise ProviderError("contacts-setup-identity-mismatch")
        return actual, email

    try:
        initial = identity()
        for binding in bindings:
            value, _ = connector._get("admission-contact", binding.resource_name, grant, current, deadline)
            _metadata_projection(value, binding.resource_name, binding.source_id, admission=True)
        if identity() != initial:
            raise ProviderError("contacts-setup-identity-mismatch")
        connector._checkpoint(selected, current, deadline, grant)
        return initial
    finally:
        connector.close()


def setup_owner_contacts(
    store,
    manager,
    account_id,
    contacts,
    expected_email,
    *,
    confirm_initial,
    acquire_candidate,
    confirm_admission,
    replace_existing=False,
    name_query=None,
    confirm_search=None,
    select_candidates=None,
    session=None,
    monotonic=time.monotonic,
    sleep=time.sleep,
):
    """Protected publication only after two explicit local reviews and repeated GET proof.

    ``acquire_candidate(InitialReview)`` is a trusted host-only code-exchange seam;
    production must call the closed Contacts-scoped PKCE flow there. There is no
    raw-token parameter, default importer, browser paste or assistant-facing path.
    """
    if (
        type(manager) is not GoogleContactsConnectionStore
        or manager.namespace != NAMESPACE
        or type(account_id) is not str
        or not _ACCOUNT.fullmatch(account_id)
        or type(replace_existing) is not bool
        or type(expected_email) is not str
        or len(expected_email) > 254
        or not _EMAIL.fullmatch(expected_email)
        or not all(
            callable(callback)
            for callback in (confirm_initial, acquire_candidate, confirm_admission, monotonic)
        )
    ):
        raise ProviderError("contacts-setup-arguments-invalid")
    picking = name_query is not None
    bindings: tuple[ContactBinding, ...]
    if picking:
        if (
            type(contacts) is not tuple
            or contacts
            or not all(callable(callback) for callback in (confirm_search, select_candidates, sleep))
        ):
            raise ProviderError("contacts-setup-arguments-invalid")
        name_query = literal_name_query(name_query)
        bindings = ()
    else:
        if confirm_search is not None or select_candidates is not None:
            raise ProviderError("contacts-setup-arguments-invalid")
        bindings = tuple(
            ContactBinding(name, pin) for name, pin in sorted(admitted_contacts(contacts).items())
        )
    state = Path(store.path).resolve().parent
    if Path(
        store.path
    ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "google-contacts" / (
        NAMESPACE + ".sqlite3"
    ):
        raise ProviderError("contacts-setup-store-mismatch")
    lock = RuntimeLock(state / "runtime/worker.lock")
    if not lock.claim():
        raise ProviderError("contacts-setup-owner-worker-active")
    try:
        owner_epoch = _owner_epoch(store, account_id)
        status, revision = manager.status(account_id), manager.revision(account_id)
        epoch = store.read_admission_epoch(NAMESPACE, account_id)
        if (
            status.get("reason")
            not in {"not-connected", "connected", "revoked", "expired", "owner-epoch-changed"}
            or type(epoch) is not int
            or epoch < 0
            or type(revision) is not int
            or not 0 <= revision < 2**63 - 1
        ):
            raise ProviderError("contacts-setup-connection-unavailable")
        with store.read_db() as db:
            mirror = Store._read_connection(db, NAMESPACE, account_id)
        if (mirror["revision"] if mirror else 0) != revision:
            raise ProviderError("contacts-setup-connection-unavailable")
        existing = status.get("connected") is True
        replacing = status.get("reason") in {"connected", "expired", "owner-epoch-changed"}
        if existing and not store.read_connection_current(NAMESPACE, account_id, revision, epoch):
            raise ProviderError("contacts-setup-connection-unavailable")
        if replacing and not replace_existing:
            raise ProviderError("contacts-setup-explicit-replacement-required")
        previous = manager.load(account_id) if existing else None
        if existing and previous is None:
            raise ProviderError("contacts-setup-connection-unavailable")

        def current():
            try:
                return (
                    _owner_epoch(store, account_id) == owner_epoch
                    and store.read_admission_epoch(NAMESPACE, account_id) == epoch
                    and manager.revision(account_id) == revision
                )
            except (ProviderError, OSError, ValueError):
                return False

        initial = InitialReview(
            account_id, expected_email, bindings, tuple(sorted(SCOPES)), CONTACT_GET, replacing, name_query
        )
        if confirm_initial(initial) is not True:
            raise ProviderError("contacts-setup-cancelled")
        if not current():
            raise ProviderError("contacts-setup-connection-changed")
        candidate = acquire_candidate(initial)
        now = store.clock()
        if (
            type(candidate) is not TokenCandidate
            or type(candidate.scopes) is not frozenset
            or candidate.scopes != SCOPES
            or type(candidate.access_token) is not str
            or not 1 <= len(candidate.access_token) <= 4096
            or not _TOKEN.fullmatch(candidate.access_token)
            or type(candidate.expires_at) not in (int, float)
            or not now < candidate.expires_at <= now + 86400
            or not math.isfinite(candidate.expires_at)
            or not current()
        ):
            raise ProviderError("contacts-setup-token-unavailable")
        pinned_subject = previous.subject if previous else None
        if picking:
            pinned_subject, _ = _verified_setup_principal(
                candidate,
                expected_email,
                prior_subject=pinned_subject,
                current=current,
                session=session,
                clock=store.clock,
                monotonic=monotonic,
            )
            selected = pick_owner_contacts(
                candidate,
                account_id,
                expected_email,
                pinned_subject,
                name_query,
                confirm_search=confirm_search,
                select_candidates=select_candidates,
                current=current,
                session=session,
                clock=store.clock,
                monotonic=monotonic,
                sleep=sleep,
            )
            if not selected:
                raise ProviderError("contacts-setup-no-selection")
            bindings = tuple(
                ContactBinding(name, pin) for name, pin in sorted(admitted_contacts(selected).items())
            )
        subject, email = _verify(
            candidate,
            account_id,
            revision,
            epoch,
            bindings,
            expected_email,
            current,
            subject=pinned_subject,
            session=session,
            clock=store.clock,
            monotonic=monotonic,
        )
        deadline = monotonic() + REVIEW_SECONDS
        if (
            confirm_admission(
                AdmissionReview(account_id, email, subject, bindings, candidate.expires_at, replacing)
            )
            is not True
        ):
            raise ProviderError("contacts-setup-cancelled-after-consent")

        def final_current():
            return current() and monotonic() < deadline and store.clock() < candidate.expires_at

        if not final_current():
            raise ProviderError("contacts-setup-connection-changed")
        _verify(
            candidate,
            account_id,
            revision,
            epoch,
            bindings,
            expected_email,
            final_current,
            subject=subject,
            session=session,
            clock=store.clock,
            monotonic=monotonic,
        )
        if not final_current():
            raise ProviderError("contacts-setup-connection-changed")
        published = manager.publish(
            account_id,
            expected_revision=revision,
            expected_epoch=epoch,
            credentials={
                "subject": subject,
                "scopes": sorted(SCOPES),
                "contacts": [
                    {"resource_name": row.resource_name, "source_id": row.source_id} for row in bindings
                ],
                "access_token": candidate.access_token,
                "expires_at": candidate.expires_at,
            },
        )
        bound = manager.load(account_id)
        if (
            type(bound) is not ContactsGrant
            or bound.revision != published
            or bound.revision != revision + 1
            or bound.subject != subject
            or bound.contacts != bindings
            or bound.scopes != SCOPES
            or not store.read_connection_current(NAMESPACE, account_id, bound.revision, bound.account_epoch)
        ):
            raise ProviderError("contacts-setup-publication-unverified")
        result = {
            "connected": True,
            "revision": bound.revision,
            "contact_count": len(bindings),
            "expires_at": bound.expires_at,
            "identity_and_contact_metadata_verified": True,
            "provider_contact_fields_read_verified": False,
            "recipient_authorized": False,
        }
        if picking:
            result["setup_picker_used"] = True
        return result
    finally:
        lock.close()


def _confirm_initial(review):
    print("VANCE | Google Contacts connection")
    print("Local owner:", review.account_id)
    print("Intended Google email:", review.expected_email)
    if review.name_query is not None:
        print(
            "Setup-only contact picker will review the exact name before searching. No runtime authorization yet."
        )
    else:
        print("Exact selected contact resource and source IDs:")
        for row in review.contacts:
            print("  ", row.resource_name, "=", row.source_id)
    print("Separate requested scopes:", *review.scopes, sep="\n  ")
    print(
        "Google's Contacts read scope covers contact records; VANCE restricts each read to this exact allowlist."
    )
    print(
        "Use the intended dedicated desktop client and decline unexpected permissions. No offline refresh, recipient binding or import."
    )
    if review.replaces_existing:
        print("Saving will replace the existing local Google Contacts read authorization.")
    return input("Type READ ONLY to open Google consent, or anything else to cancel: ").strip() == "READ ONLY"


def _confirm_admission(review):
    from .store import utc

    print("Verified Google email:", review.verified_email)
    print("Verified Google subject:", review.verified_subject)
    print("Exact admitted contact resource and source IDs:")
    for row in review.contacts:
        print("  ", row.resource_name, "=", row.source_id)
    print("Authorization expires:", utc(review.expires_at))
    print(
        "Exact selected contact metadata was rechecked. This grants only the exact read, no recipient authorization."
    )


def _confirm_search(review):
    print("VANCE | Private one-time Contacts setup lookup")
    print("Verified intended Google email:", review.expected_email)
    print("Exact literal name phrase:", review.query)
    print(
        f"One empty-query cache warmup (up to {review.warmup_limit} metadata-only result) then wait {review.warmup_seconds:g}s and one exact query (up to {review.result_limit} results)."
    )
    print("Contact-only fields:", review.fields)
    print(
        "Candidates show literal names and masked field hints only. Results may be incomplete; no recipient will be authorized."
    )
    return (
        input("Type SEARCH READ ONLY to run this exact lookup, or anything else to cancel: ").strip()
        == "SEARCH READ ONLY"
    )


def _select_candidates(review):
    print(
        f"Google returned {review.returned_count} match(es); {review.excluded_non_name_count} not matching the literal display-name phrase were excluded."
    )
    if review.possibly_capped:
        print("The result limit was reached. Other contacts may exist.")
    if not review.candidates:
        print("No selectable exact-name candidates in this bounded result. Nothing will be saved.")
        return ()
    print("Review literal names, masked field hints and exact pins. None of these is a verified recipient.")
    for index, row in enumerate(review.candidates, 1):
        print(f"{index}. {row.display_name}  [{row.binding.resource_name} = {row.binding.source_id}]")
        print(f"   {row.email_fields} email field(s):", ", ".join(row.email_hints) or "no masked hint")
        print(f"   {row.phone_fields} phone field(s):", ", ".join(row.phone_hints) or "no masked hint")
    answer = input("Type exact row number(s), separated by commas, or Enter to cancel: ").strip()
    if not answer:
        return ()
    if len(answer) > 80 or not re.fullmatch(r"[1-9][0-9]?(?:, *[1-9][0-9]?)*", answer, re.ASCII):
        raise ProviderError("contacts-discovery-selection-invalid")
    return tuple(int(value) for value in answer.split(","))
    return (
        input("Type CONNECT to save this exact local grant, or anything else to cancel: ").strip()
        == "CONNECT"
    )


def _contact_arg(value):
    parts = value.split("=", 1)
    if len(parts) != 2:
        raise argparse.ArgumentTypeError("Expected one exact people/câ€¦=CONTACT-source-ID binding")
    row = ContactBinding(*parts)
    try:
        admitted_contacts((row,))
    except ProviderError:
        raise argparse.ArgumentTypeError("Invalid contact resource or source ID") from None
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description="Explicit owner-local Google Contacts PKCE read admission.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--account", required=True)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--contact-binding", type=_contact_arg, action="append")
    choice.add_argument(
        "--pick-contact",
        action="store_true",
        help="Enter one private literal name phrase interactively after opening this setup terminal.",
    )
    parser.add_argument("--expected-email", required=True)
    parser.add_argument("--replace-existing", action="store_true")
    args = parser.parse_args(argv)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Contacts setup requires a private interactive owner-local terminal.", file=sys.stderr)
        return 1
    from .config import read_config, build_contacts_services

    try:
        config = read_config(args.config)
        profile = config.get("google_contacts")
        if (
            type(profile) is not dict
            or profile.get("enabled") is not True
            or profile.get("operations") != [CONTACT_GET]
            or not re.fullmatch(
                r"VANCE_GOOGLE_CONTACTS_[A-Z0-9_]*ENCRYPTION_KEY", profile.get("encryption_key_env", "")
            )
        ):
            raise ProviderError("contacts-setup-profile-unavailable")
        client = Path(profile["client_secrets_file"])
        if not client.is_absolute():
            raise ProviderError("contacts-oauth-client-invalid")
        for peer in (
            "google",
            "google_workspace",
            "google_sheets",
            "google_tasks",
            "google_slides",
            "google_classroom",
            "google_forms",
            "google_chat",
        ):
            other = config.get(peer, {}).get("client_secrets_file")
            if other and (args.config.resolve().parent / Path(other)).resolve() == client.resolve():
                raise ProviderError("contacts-setup-client-not-independent")
        assert_classroom_peer_config(config, "google_contacts")
        path = Path(config["state_directory"]) / "pilot.sqlite3"
        if not path.is_file():
            raise ProviderError("contacts-setup-owner-store-unavailable")
        store = Store(path)
        manager, _, offered = build_contacts_services(config, store)
        if manager is None or set(offered) != {CONTACT_GET}:
            raise ProviderError("contacts-setup-profile-unavailable")
        picker = {}
        if args.pick_contact:
            query = literal_name_query(
                input("Enter one literal contact name phrase (not an address or phone number): ")
            )
            picker = {
                "name_query": query,
                "confirm_search": _confirm_search,
                "select_candidates": _select_candidates,
            }

        def acquire(review):
            desktop = load_client(client, profile="contacts")
            assert_classroom_peer_config(config, "google_contacts", own_client_id=desktop.client_id)
            proof = await_consent(desktop, review.expected_email, profile="contacts")
            return exchange(desktop, proof, clock=store.clock, profile="contacts")

        result = setup_owner_contacts(
            store,
            manager,
            args.account,
            tuple(args.contact_binding or ()),
            args.expected_email,
            confirm_initial=_confirm_initial,
            acquire_candidate=acquire,
            confirm_admission=_confirm_admission,
            replace_existing=args.replace_existing,
            **picker,
        )
    except (EOFError, KeyboardInterrupt):
        print(
            "Contacts setup cancelled. Google consent may exist independently of local admission.",
            file=sys.stderr,
        )
        return 1
    except ProviderError as error:
        code = (
            error.code
            if type(error.code) is str
            and re.fullmatch(r"(?:contacts|read-grant|permission|google-oauth)-[a-z0-9-]{1,100}", error.code)
            else "contacts-setup-unverified"
        )
        print("Contacts setup not confirmed:", code, file=sys.stderr)
        print(
            "Google authorization may exist independently of local publication; inspect your Google account before retrying.",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        print("Contacts setup configuration unavailable or invalid.", file=sys.stderr)
        return 1
    print(f"Saved local Google Contacts read authorization for {result['contact_count']} exact contact(s).")
    if result.get("setup_picker_used") is True:
        print("Picker candidates were transient; only the selected resource/source pins are saved.")
    print(
        "Identity and contact metadata verified; actual contact fields and handset delivery remain separate tests. No recipient authorized."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
