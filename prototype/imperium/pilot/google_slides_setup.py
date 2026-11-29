"""Explicit owner-local Google Slides metadata admission; never an assistant tool."""

import argparse
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote

import requests

from .contracts import ProviderError
from .google import USERINFO_URL, _EMAIL, _unique_json_object, _reject_json_constant
from .google_sheets_oauth import (
    TokenCandidate,
    await_consent,
    exchange,
    load_client,
    assert_classroom_peer_config,
)
from .google_slides_connection import GoogleSlidesConnectionStore
from .google_slides_provider import (
    API,
    NAMESPACE,
    SCOPES,
    PRESENTATION_GET,
    PAGE_READ,
    METADATA_FIELDS,
    COMMENTS_MODE,
    MAX_ADMITTED_PAGES,
    MAX_SLIDE_IDS,
    MAX_RESPONSE,
    GoogleSlidesGrant,
    SlidesPresentationBinding,
    admitted_presentations,
    presentation_id,
    page_id,
    _ACCOUNT,
    _SUBJECT,
    _TOKEN,
    _metadata,
    _summary,
)
from .store import Store, utc
from .supervision import RuntimeLock

VERIFY_SECONDS = 90.0
PICKER_SECONDS = 120.0
REVIEW_SECONDS = 180.0
OPERATIONS = frozenset({PRESENTATION_GET, PAGE_READ})


@dataclass(frozen=True)
class InitialReview:
    account_id: str
    expected_email: str = field(repr=False)
    presentation_id: str = field(repr=False)
    page_ids: tuple[str, ...] = field(repr=False)
    scopes: tuple[str, ...]
    operations: tuple[str, ...]
    replaces_existing: bool
    pick_pages: bool
    metadata_only: bool


@dataclass(frozen=True)
class PickerReview:
    account_id: str
    verified_email: str = field(repr=False)
    verified_subject: str = field(repr=False)
    presentation_id: str = field(repr=False)
    limit: int = MAX_SLIDE_IDS


@dataclass(frozen=True)
class PageMetadata:
    page_id: str = field(repr=False)
    ordinal: int
    is_skipped: bool


@dataclass(frozen=True)
class PresentationReview:
    presentation_id: str = field(repr=False)
    title: str = field(repr=False)
    title_characters: int
    title_truncated: bool
    slide_count: int
    pages: tuple[PageMetadata, ...] = field(repr=False)
    exhaustive: bool


@dataclass(frozen=True)
class AdmissionReview:
    account_id: str
    verified_email: str = field(repr=False)
    verified_subject: str = field(repr=False)
    presentation: PresentationReview = field(repr=False)
    expires_at: float
    replaces_existing: bool


def _review(metadata, ids=None):
    summary = _summary(metadata)
    pages = tuple(
        PageMetadata(row["page_id"], row["ordinal"], row["is_skipped"])
        for row in (metadata["slides"][:MAX_SLIDE_IDS] if ids is None else metadata["slides"])
        if ids is None or row["page_id"] in ids
    )
    if ids is not None and {row.page_id for row in pages} != set(ids):
        raise ProviderError("slides-setup-page-not-member")
    return PresentationReview(
        metadata["presentation_id"],
        summary["title"]["text"],
        summary["title"]["characters"],
        summary["title"]["truncated"],
        summary["slide_count"],
        pages,
        len(pages) == summary["slide_count"],
    )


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
        raise ProviderError("slides-setup-owner-unavailable") from None


class _SetupHttp:
    """Closed metadata-only host setup transport; no page contents or arbitrary URL."""

    def __init__(self, candidate, expected_email, subject, current, clock, monotonic, session):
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
            raise ProviderError("slides-setup-connection-changed") from None
        if not valid:
            raise ProviderError("slides-setup-connection-changed")
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or not now < self.candidate.expires_at <= now + 86400
        ):
            raise ProviderError("slides-setup-token-unavailable")
        if not math.isfinite(remaining) or remaining <= 0:
            raise ProviderError("slides-setup-deadline")
        return remaining

    def request(self, kind, deadline, *, selected=None):
        remaining = self.checkpoint(deadline)
        if kind == "identity" and selected is None:
            url, params = USERINFO_URL, {}
        elif kind == "metadata":
            url, params = (
                API + "/" + quote(presentation_id(selected, argument=True), safe=""),
                {"fields": METADATA_FIELDS, "commentsViewMode": COMMENTS_MODE},
            )
        else:
            raise ProviderError("slides-setup-request-invalid")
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
                        401: "slides-setup-token-unavailable",
                        403: "slides-setup-access-denied",
                        404: "slides-setup-presentation-not-found",
                        429: "slides-setup-rate-limited",
                    }.get(response.status_code, "slides-setup-http-error")
                    if type(response.status_code) is int
                    else "slides-setup-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("slides-setup-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self.checkpoint(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("slides-setup-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("slides-setup-response-limit")
                chunks.append(chunk)
            value = json.loads(
                b"".join(chunks).decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("slides-setup-response-invalid")
        except requests.RequestException:
            raise ProviderError("slides-setup-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("slides-setup-response-invalid") from None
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
            or not _SUBJECT.fullmatch(subject)
            or (self.subject is not None and subject != self.subject)
            or value.get("email_verified") is not True
            or type(email) is not str
            or len(email) > 254
            or not _EMAIL.fullmatch(email)
            or email.casefold() != self.expected_email.casefold()
        ):
            raise ProviderError("slides-setup-identity-mismatch")
        self.subject = subject
        return subject, email

    def verify_presentation(self, selected, *, deadline=None):
        deadline = self.monotonic() + VERIFY_SECONDS if deadline is None else deadline
        identity = self.identity(deadline)
        metadata = _metadata(self.request("metadata", deadline, selected=selected), selected)
        if self.identity(deadline) != identity:
            raise ProviderError("slides-setup-identity-mismatch")
        self.checkpoint(deadline)
        return identity, metadata

    def pick(self, account, selected, confirm_picker, select_pages):
        deadline = self.monotonic() + VERIFY_SECONDS
        identity = self.identity(deadline)
        if confirm_picker(PickerReview(account, identity[1], identity[0], selected)) is not True:
            raise ProviderError("slides-setup-picker-cancelled")
        actual, metadata = self.verify_presentation(selected)
        if actual != identity:
            raise ProviderError("slides-setup-identity-mismatch")
        review = _review(metadata)
        selection_deadline = self.monotonic() + PICKER_SECONDS
        indices = select_pages(review)
        self.checkpoint(selection_deadline)
        if indices is None:
            raise ProviderError("slides-setup-no-selection")
        if (
            type(indices) is not tuple
            or not 1 <= len(indices) <= MAX_ADMITTED_PAGES
            or any(type(index) is not int or not 1 <= index <= len(review.pages) for index in indices)
            or len(indices) != len(set(indices))
        ):
            raise ProviderError("slides-setup-selection-invalid")
        return tuple(sorted(review.pages[index - 1].page_id for index in indices)), metadata


def setup_owner_slides(
    store,
    manager,
    account_id,
    selected,
    page_ids,
    expected_email,
    *,
    confirm_initial,
    acquire_candidate,
    confirm_admission,
    operations=(PRESENTATION_GET, PAGE_READ),
    metadata_only=False,
    pick_pages=False,
    confirm_picker=None,
    select_pages=None,
    replace_existing=False,
    session=None,
    monotonic=time.monotonic,
):
    """Consent, exact metadata proof, reviewed page membership and protected CAS."""
    if (
        type(manager) is not GoogleSlidesConnectionStore
        or manager.namespace != NAMESPACE
        or type(account_id) is not str
        or not _ACCOUNT.fullmatch(account_id)
        or type(expected_email) is not str
        or len(expected_email) > 254
        or not _EMAIL.fullmatch(expected_email)
        or any(type(item) is not bool for item in (metadata_only, pick_pages, replace_existing))
        or type(operations) not in (tuple, list)
        or not operations
        or any(type(item) is not str or item not in OPERATIONS for item in operations)
        or len(set(operations)) != len(operations)
        or type(page_ids) is not tuple
        or sum((metadata_only, pick_pages, bool(page_ids))) != 1
        or not all(
            callable(callback)
            for callback in (confirm_initial, acquire_candidate, confirm_admission, monotonic)
        )
        or (pick_pages and not all(callable(callback) for callback in (confirm_picker, select_pages)))
        or (not pick_pages and (confirm_picker is not None or select_pages is not None))
        or (metadata_only and PRESENTATION_GET not in operations)
        or ((pick_pages or page_ids) and PAGE_READ not in operations)
    ):
        raise ProviderError("slides-setup-arguments-invalid")
    selected = presentation_id(selected, argument=True)
    admitted_presentations((SlidesPresentationBinding(selected, page_ids),))
    ids = tuple(sorted(page_ids))
    state = Path(store.path).resolve().parent
    if Path(
        store.path
    ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "google-slides" / (
        NAMESPACE + ".sqlite3"
    ):
        raise ProviderError("slides-setup-store-mismatch")
    lock = RuntimeLock(state / "runtime/worker.lock")
    if not lock.claim():
        raise ProviderError("slides-setup-owner-worker-active")
    client = None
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
            raise ProviderError("slides-setup-connection-unavailable")
        with store.read_db() as db:
            mirror = Store._read_connection(db, NAMESPACE, account_id)
        if (mirror["revision"] if mirror else 0) != revision:
            raise ProviderError("slides-setup-connection-unavailable")
        existing = status.get("connected") is True
        replacing = status.get("reason") in {"connected", "expired", "owner-epoch-changed"}
        if existing and not store.read_connection_current(NAMESPACE, account_id, revision, epoch):
            raise ProviderError("slides-setup-connection-unavailable")
        if replacing and not replace_existing:
            raise ProviderError("slides-setup-explicit-replacement-required")
        previous = manager.load(account_id) if existing else None
        if existing and previous is None:
            raise ProviderError("slides-setup-connection-unavailable")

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
            account_id,
            expected_email,
            selected,
            ids,
            tuple(sorted(SCOPES)),
            tuple(sorted(operations)),
            replacing,
            pick_pages,
            metadata_only,
        )
        if confirm_initial(initial) is not True:
            raise ProviderError("slides-setup-cancelled")
        if not current():
            raise ProviderError("slides-setup-connection-changed")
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
            raise ProviderError("slides-setup-token-unavailable")
        client = _SetupHttp(
            candidate,
            expected_email,
            previous.subject if previous else None,
            current,
            store.clock,
            monotonic,
            session,
        )
        chosen = None
        if pick_pages:
            ids, chosen = client.pick(account_id, selected, confirm_picker, select_pages)
            admitted_presentations((SlidesPresentationBinding(selected, ids),))
        identity, reviewed = client.verify_presentation(selected)
        if chosen is not None and chosen != reviewed:
            raise ProviderError("slides-setup-presentation-changed")
        selected_review = _review(reviewed, ids)
        subject, email = identity
        deadline = monotonic() + REVIEW_SECONDS
        if (
            confirm_admission(
                AdmissionReview(account_id, email, subject, selected_review, candidate.expires_at, replacing)
            )
            is not True
        ):
            raise ProviderError("slides-setup-cancelled-after-consent")
        client.checkpoint(deadline)
        verified, final = client.verify_presentation(
            selected, deadline=min(deadline, monotonic() + VERIFY_SECONDS)
        )
        if final != reviewed or verified != identity:
            raise ProviderError("slides-setup-presentation-changed")
        client.checkpoint(deadline)
        published = manager.publish(
            account_id,
            expected_revision=revision,
            expected_epoch=epoch,
            credentials={
                "subject": subject,
                "scopes": sorted(SCOPES),
                "presentations": [{"presentation_id": selected, "page_ids": list(ids)}],
                "access_token": candidate.access_token,
                "expires_at": candidate.expires_at,
            },
        )
        bound = manager.load(account_id)
        if (
            type(bound) is not GoogleSlidesGrant
            or bound.revision != published
            or bound.revision != revision + 1
            or bound.subject != subject
            or bound.presentations != (SlidesPresentationBinding(selected, ids),)
            or bound.scopes != SCOPES
            or not store.read_connection_current(NAMESPACE, account_id, bound.revision, bound.account_epoch)
        ):
            raise ProviderError("slides-setup-publication-unverified")
        return {
            "connected": True,
            "revision": bound.revision,
            "presentation_count": 1,
            "page_count": len(ids),
            "expires_at": bound.expires_at,
            "identity_and_presentation_metadata_verified": True,
            "provider_page_read_verified": False,
            "setup_picker_used": pick_pages,
        }
    finally:
        if client is not None:
            client.close()
        lock.close()


def _confirm_initial(review):
    print("VANCE | Google Slides connection")
    print("Local owner:", review.account_id)
    print("Intended Google email:", review.expected_email)
    print("Exact presentation ID:", review.presentation_id)
    if review.pick_pages:
        print("A one-time picker will show bounded slide metadata only.")
    elif review.metadata_only:
        print("Presentation metadata only; no page reads admitted.")
    else:
        print("Exact selected slide IDs:", *review.page_ids, sep="\n  ")
    print("Separate requested scopes:", *review.scopes, sep="\n  ")
    print("Locally configured read operations:", *review.operations, sep="\n  ")
    print(
        "Google's read scope is broader than VANCE's exact local admission. No Drive discovery, writes, refresh or imports."
    )
    if review.replaces_existing:
        print("Saving replaces the entire previous local Slides read authorization.")
    return input("Type READ ONLY to open Google consent, or anything else to cancel: ").strip() == "READ ONLY"


def _confirm_picker(review):
    print("Verified intended Google email:", review.verified_email)
    print("Exact presentation ID:", review.presentation_id)
    print(
        f"One metadata GET; at most {review.limit} slide IDs shown, no page body or alternate presentation lookup."
    )
    return (
        input("Type PAGE READ ONLY to review these candidates, or anything else to cancel: ").strip()
        == "PAGE READ ONLY"
    )


def _show(review):
    print("Presentation:", review.title or "(empty title)")
    if review.title_truncated:
        print(f"Title preview truncated; {review.title_characters} characters total.")
    print("Exact presentation ID:", review.presentation_id)
    print(
        f"Presentation has {review.slide_count} slides; showing {len(review.pages)} selected metadata rows."
    )
    for index, row in enumerate(review.pages, 1):
        print(f"{index}. slide {row.ordinal} [{row.page_id}]" + (" (skipped)" if row.is_skipped else ""))


def _select_pages(review):
    _show(review)
    if not review.exhaustive:
        print(
            "Only the first bounded metadata rows are selectable here. Exact IDs may be entered in a separate setup."
        )
    if not review.pages:
        print("No selectable slides; use the explicit metadata-only mode instead.")
        return None
    answer = input("Type exact row number(s) separated by commas, or Enter to cancel: ").strip()
    if not answer:
        return None
    if len(answer) > 100 or not re.fullmatch(r"[1-9][0-9]?(?:, *[1-9][0-9]?)*", answer, re.ASCII):
        raise ProviderError("slides-setup-selection-invalid")
    return tuple(int(value) for value in answer.split(","))


def _confirm_admission(review):
    print("Verified Google email:", review.verified_email)
    print("Verified Google subject:", review.verified_subject)
    _show(review.presentation)
    print("Authorization expires:", utc(review.expires_at))
    print(
        "No page content retrieved. This admits only the selected presentation and pages; never edits or local imports."
    )
    return (
        input("Type CONNECT to save this exact local grant, or anything else to cancel: ").strip()
        == "CONNECT"
    )


def _binding_arg(validate):
    def parse(value):
        try:
            return validate(value, argument=True)
        except ProviderError:
            raise argparse.ArgumentTypeError(
                "Expected a supported exact literal ID, not a URL or title"
            ) from None

    return parse


def main(argv=None):
    parser = argparse.ArgumentParser(description="Explicit owner-local Google Slides PKCE read admission.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument("--presentation-id", type=_binding_arg(presentation_id), required=True)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--page-id", type=_binding_arg(page_id), action="append")
    choice.add_argument("--pick-pages", action="store_true")
    choice.add_argument("--metadata-only", action="store_true")
    parser.add_argument("--expected-email", required=True)
    parser.add_argument("--replace-existing", action="store_true")
    args = parser.parse_args(argv)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Slides setup requires a private interactive owner-local terminal.", file=sys.stderr)
        return 1
    # Imported only at CLI invocation; the setup contract itself has no runtime side effects.
    from .config import read_config, build_slides_services

    try:
        config = read_config(args.config)
        profile = config.get("google_slides")
        if (
            type(profile) is not dict
            or profile.get("enabled") is not True
            or type(profile.get("operations")) is not list
            or not profile["operations"]
            or any(type(item) is not str or item not in OPERATIONS for item in profile["operations"])
            or len(set(profile["operations"])) != len(profile["operations"])
            or not re.fullmatch(
                r"VANCE_GOOGLE_SLIDES_[A-Z0-9_]*ENCRYPTION_KEY", profile.get("encryption_key_env", "")
            )
        ):
            raise ProviderError("slides-setup-profile-unavailable")
        client = Path(profile["client_secrets_file"])
        if not client.is_absolute():
            raise ProviderError("slides-oauth-client-invalid")
        for peer in (
            "google",
            "google_workspace",
            "google_sheets",
            "google_contacts",
            "google_tasks",
            "google_classroom",
            "google_forms",
            "google_chat",
        ):
            other = config.get(peer, {}).get("client_secrets_file")
            if other and (args.config.resolve().parent / Path(other)).resolve() == client.resolve():
                raise ProviderError("slides-setup-client-not-independent")
        assert_classroom_peer_config(config, "google_slides")
        path = Path(config["state_directory"]) / "pilot.sqlite3"
        if not path.is_file():
            raise ProviderError("slides-setup-owner-store-unavailable")
        store = Store(path)
        manager, _, offered = build_slides_services(config, store)
        if manager is None or set(offered) != set(profile["operations"]):
            raise ProviderError("slides-setup-profile-unavailable")

        def acquire(review):
            desktop = load_client(client, profile="slides")
            assert_classroom_peer_config(config, "google_slides", own_client_id=desktop.client_id)
            proof = await_consent(desktop, review.expected_email, profile="slides")
            return exchange(desktop, proof, clock=store.clock, profile="slides")

        picker = (
            {"pick_pages": True, "confirm_picker": _confirm_picker, "select_pages": _select_pages}
            if args.pick_pages
            else {}
        )
        result = setup_owner_slides(
            store,
            manager,
            args.account,
            args.presentation_id,
            tuple(args.page_id or ()),
            args.expected_email,
            confirm_initial=_confirm_initial,
            acquire_candidate=acquire,
            confirm_admission=_confirm_admission,
            operations=tuple(offered),
            metadata_only=args.metadata_only,
            replace_existing=args.replace_existing,
            **picker,
        )
    except (EOFError, KeyboardInterrupt):
        print(
            "Slides setup cancelled. Google consent may exist independently of local admission.",
            file=sys.stderr,
        )
        return 1
    except ProviderError as error:
        code = (
            error.code
            if type(error.code) is str
            and re.fullmatch(r"(?:slides|read-grant|permission|google-oauth)-[a-z0-9-]{1,100}", error.code)
            else "slides-setup-unverified"
        )
        print("Slides setup not confirmed:", code, file=sys.stderr)
        print(
            "Google authorization may exist independently of local publication; inspect your Google account before retrying.",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        print("Slides setup configuration unavailable or invalid.", file=sys.stderr)
        return 1
    print(
        f"Saved local Google Slides read authorization for one exact presentation and {result['page_count']} pages."
    )
    print(
        "Identity and presentation metadata verified; actual page reads and handset delivery remain separate tests. No slide content imported or modified."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
