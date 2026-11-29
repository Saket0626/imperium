"""Explicit owner-local Google Tasks read admission; never an assistant tool."""

import argparse
from dataclasses import dataclass, field
from hashlib import sha256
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
from .google_tasks_connection import GoogleTasksConnectionStore
from .google_tasks_provider import (
    API,
    NAMESPACE,
    SCOPES,
    METADATA,
    TASKS_LIST,
    METADATA_FIELDS,
    MAX_LISTS,
    MAX_RESPONSE,
    GoogleTasksGrant,
    admitted_ids,
    tasklist_id,
    _ACCOUNT,
    _SUBJECT,
    _TOKEN,
    _literal,
    _metadata,
)
from .store import Store, utc
from .supervision import RuntimeLock


CATALOG_FIELDS = "kind,etag,nextPageToken,items(" + METADATA_FIELDS + ")"
CATALOG_LIMIT = MAX_LISTS
VERIFY_SECONDS = 90.0
PICKER_SECONDS = 120.0
REVIEW_SECONDS = 180.0
OPERATIONS = frozenset({METADATA, TASKS_LIST})


@dataclass(frozen=True)
class InitialReview:
    account_id: str
    expected_email: str = field(repr=False)
    tasklist_ids: tuple[str, ...] = field(repr=False)
    scopes: tuple[str, ...]
    operations: tuple[str, ...]
    replaces_existing: bool
    pick_lists: bool


@dataclass(frozen=True)
class ListMetadata:
    tasklist_id: str = field(repr=False)
    title: str = field(repr=False)
    title_characters: int
    title_truncated: bool
    updated_at: str = field(repr=False)
    etag: str = field(repr=False)
    fingerprint: str = field(repr=False)


@dataclass(frozen=True)
class PickerReview:
    account_id: str
    verified_email: str = field(repr=False)
    verified_subject: str = field(repr=False)
    limit: int = CATALOG_LIMIT
    fields: str = CATALOG_FIELDS


@dataclass(frozen=True)
class CatalogReview:
    candidates: tuple[ListMetadata, ...] = field(repr=False)
    continuation_reported: bool
    limit: int = CATALOG_LIMIT
    exhaustive: bool = False


@dataclass(frozen=True)
class AdmissionReview:
    account_id: str
    verified_email: str = field(repr=False)
    verified_subject: str = field(repr=False)
    lists: tuple[ListMetadata, ...] = field(repr=False)
    expires_at: float
    replaces_existing: bool

    @property
    def tasklist_ids(self):
        return tuple(row.tasklist_id for row in self.lists)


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
        raise ProviderError("tasks-setup-owner-unavailable") from None


def _list_metadata(value, selected):
    projected = _metadata(value, selected)
    title = projected["title"]
    # Canonical equality covers the full provider title even if the local
    # review shows only its bounded preview. No raw title or fingerprint stored.
    fingerprint = sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
            "utf-8"
        )
    ).hexdigest()
    return ListMetadata(
        selected,
        title["text"],
        title["characters"],
        title["truncated"],
        projected["updated_at"],
        projected["etag"],
        fingerprint,
    )


def _catalog(value):
    if (
        type(value) is not dict
        or not {"kind", "etag"} <= set(value)
        or set(value) - {"kind", "etag", "items", "nextPageToken"}
        or value["kind"] != "tasks#taskLists"
    ):
        raise ProviderError("tasks-setup-catalog-invalid")
    _literal(value["etag"], 256)
    rows = value.get("items", [])
    if type(rows) is not list or len(rows) > CATALOG_LIMIT:
        raise ProviderError("tasks-setup-catalog-limit")
    results = []
    for row in rows:
        if type(row) is not dict:
            raise ProviderError("tasks-setup-catalog-invalid")
        selected = tasklist_id(row.get("id"))
        results.append(_list_metadata(row, selected))
    if results:
        admitted_ids(tuple(row.tasklist_id for row in results))
    continuation = "nextPageToken" in value
    if continuation:
        _literal(value["nextPageToken"], 4096)
    return CatalogReview(tuple(results), continuation)


class _SetupHttp:
    """Closed metadata-only host setup transport; no task page or arbitrary URL."""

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
            raise ProviderError("tasks-setup-connection-changed") from None
        if not valid:
            raise ProviderError("tasks-setup-connection-changed")
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or not now < self.candidate.expires_at <= now + 86400
        ):
            raise ProviderError("tasks-setup-token-unavailable")
        if not math.isfinite(remaining) or remaining <= 0:
            raise ProviderError("tasks-setup-deadline")
        return remaining

    def request(self, kind, deadline, *, selected=None):
        remaining = self.checkpoint(deadline)
        if kind == "identity" and selected is None:
            url, params = USERINFO_URL, {}
        elif kind == "catalog" and selected is None:
            url, params = (
                API + "/users/@me/lists",
                {"maxResults": str(CATALOG_LIMIT), "fields": CATALOG_FIELDS},
            )
        elif kind == "metadata":
            url, params = (
                API + "/users/@me/lists/" + quote(tasklist_id(selected, argument=True), safe=""),
                {"fields": METADATA_FIELDS},
            )
        else:
            raise ProviderError("tasks-setup-request-invalid")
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
                        401: "tasks-setup-token-unavailable",
                        403: "tasks-setup-access-denied",
                        404: "tasks-setup-list-not-found",
                        429: "tasks-setup-rate-limited",
                    }.get(response.status_code, "tasks-setup-http-error")
                    if type(response.status_code) is int
                    else "tasks-setup-http-error"
                )
                raise ProviderError(code)
            if response.headers.get("Content-Type", "").split(";", 1)[
                0
            ].strip().lower() != "application/json" or response.headers.get("Content-Encoding") not in (
                None,
                "identity",
            ):
                raise ProviderError("tasks-setup-response-invalid")
            chunks, size = [], 0
            for chunk in response.iter_content(16384):
                self.checkpoint(deadline)
                if type(chunk) is not bytes:
                    raise ProviderError("tasks-setup-response-invalid")
                size += len(chunk)
                if size > MAX_RESPONSE:
                    raise ProviderError("tasks-setup-response-limit")
                chunks.append(chunk)
            value = json.loads(
                b"".join(chunks).decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_json_constant,
            )
            if type(value) is not dict:
                raise ProviderError("tasks-setup-response-invalid")
        except requests.RequestException:
            raise ProviderError("tasks-setup-network-error") from None
        except (ValueError, UnicodeError, RecursionError, TypeError, AttributeError, OverflowError):
            raise ProviderError("tasks-setup-response-invalid") from None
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
            raise ProviderError("tasks-setup-identity-mismatch")
        self.subject = subject
        return subject, email

    def verify_lists(self, ids, *, deadline=None):
        deadline = self.monotonic() + VERIFY_SECONDS if deadline is None else deadline
        first = self.identity(deadline)
        rows = tuple(
            _list_metadata(self.request("metadata", deadline, selected=selected), selected)
            for selected in ids
        )
        if self.identity(deadline) != first:
            raise ProviderError("tasks-setup-identity-mismatch")
        self.checkpoint(deadline)
        return first, rows

    def pick(self, account, confirm_picker, select_lists):
        deadline = self.monotonic() + VERIFY_SECONDS
        first = self.identity(deadline)
        if confirm_picker(PickerReview(account, first[1], first[0])) is not True:
            raise ProviderError("tasks-setup-picker-cancelled")
        # Explicit confirmation then recheck the exact same principal before
        # the one bounded catalogue GET. No raw tasks are requested.
        deadline = self.monotonic() + VERIFY_SECONDS
        if self.identity(deadline) != first:
            raise ProviderError("tasks-setup-identity-mismatch")
        review = _catalog(self.request("catalog", deadline))
        if self.identity(deadline) != first:
            raise ProviderError("tasks-setup-identity-mismatch")
        self.checkpoint(deadline)
        selection_deadline = self.monotonic() + PICKER_SECONDS
        selected = select_lists(review)
        self.checkpoint(selection_deadline)
        if selected is None or type(selected) is tuple and not selected:
            raise ProviderError("tasks-setup-no-selection")
        if (
            type(selected) is not tuple
            or any(type(index) is not int or not 1 <= index <= len(review.candidates) for index in selected)
            or len(selected) != len(set(selected))
        ):
            raise ProviderError("tasks-setup-selection-invalid")
        return tuple(
            sorted((review.candidates[index - 1] for index in selected), key=lambda row: row.tasklist_id)
        )


def setup_owner_tasks(
    store,
    manager,
    account_id,
    tasklist_ids,
    expected_email,
    *,
    confirm_initial,
    acquire_candidate,
    confirm_admission,
    operations=(METADATA, TASKS_LIST),
    pick_lists=False,
    confirm_picker=None,
    select_lists=None,
    replace_existing=False,
    session=None,
    monotonic=time.monotonic,
):
    """Explicit local owner consent, exact list proof and bounded CAS. No raw token import."""
    if (
        type(manager) is not GoogleTasksConnectionStore
        or manager.namespace != NAMESPACE
        or type(account_id) is not str
        or not _ACCOUNT.fullmatch(account_id)
        or type(expected_email) is not str
        or len(expected_email) > 254
        or not _EMAIL.fullmatch(expected_email)
        or type(replace_existing) is not bool
        or type(pick_lists) is not bool
        or type(operations) not in (tuple, list)
        or not operations
        or any(type(item) is not str or item not in OPERATIONS for item in operations)
        or len(set(operations)) != len(operations)
        or not all(
            callable(callback)
            for callback in (confirm_initial, acquire_candidate, confirm_admission, monotonic)
        )
    ):
        raise ProviderError("tasks-setup-arguments-invalid")
    ids: tuple[str, ...]
    if pick_lists:
        if (
            type(tasklist_ids) is not tuple
            or tasklist_ids
            or not all(callable(callback) for callback in (confirm_picker, select_lists))
        ):
            raise ProviderError("tasks-setup-arguments-invalid")
        ids = ()
    else:
        if confirm_picker is not None or select_lists is not None:
            raise ProviderError("tasks-setup-arguments-invalid")
        ids = tuple(sorted(admitted_ids(tasklist_ids)))
    state = Path(store.path).resolve().parent
    if Path(
        store.path
    ).resolve() != state / "pilot.sqlite3" or manager.path.resolve() != state / "google-tasks" / (
        NAMESPACE + ".sqlite3"
    ):
        raise ProviderError("tasks-setup-store-mismatch")
    lock = RuntimeLock(state / "runtime/worker.lock")
    if not lock.claim():
        raise ProviderError("tasks-setup-owner-worker-active")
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
            raise ProviderError("tasks-setup-connection-unavailable")
        with store.read_db() as db:
            mirror = Store._read_connection(db, NAMESPACE, account_id)
        if (mirror["revision"] if mirror else 0) != revision:
            raise ProviderError("tasks-setup-connection-unavailable")
        existing = status.get("connected") is True
        replacing = status.get("reason") in {"connected", "expired", "owner-epoch-changed"}
        if existing and not store.read_connection_current(NAMESPACE, account_id, revision, epoch):
            raise ProviderError("tasks-setup-connection-unavailable")
        if replacing and not replace_existing:
            raise ProviderError("tasks-setup-explicit-replacement-required")
        previous = manager.load(account_id) if existing else None
        if existing and previous is None:
            raise ProviderError("tasks-setup-connection-unavailable")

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
            ids,
            tuple(sorted(SCOPES)),
            tuple(sorted(operations)),
            replacing,
            pick_lists,
        )
        if confirm_initial(initial) is not True:
            raise ProviderError("tasks-setup-cancelled")
        if not current():
            raise ProviderError("tasks-setup-connection-changed")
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
            raise ProviderError("tasks-setup-token-unavailable")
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
        if pick_lists:
            chosen = client.pick(account_id, confirm_picker, select_lists)
            ids = tuple(row.tasklist_id for row in chosen)
            admitted_ids(ids)
        identity, reviewed = client.verify_lists(ids)
        if chosen is not None and reviewed != chosen:
            raise ProviderError("tasks-setup-list-changed")
        subject, email = identity
        deadline = monotonic() + REVIEW_SECONDS
        if (
            confirm_admission(
                AdmissionReview(account_id, email, subject, reviewed, candidate.expires_at, replacing)
            )
            is not True
        ):
            raise ProviderError("tasks-setup-cancelled-after-consent")
        client.checkpoint(deadline)
        # Recheck the exact full metadata and same principal before publication,
        # within the original explicit review deadline, not a new open window.
        verified, final = client.verify_lists(ids, deadline=min(deadline, monotonic() + VERIFY_SECONDS))
        if final != reviewed or verified != identity:
            raise ProviderError("tasks-setup-list-changed")
        client.checkpoint(deadline)
        published = manager.publish(
            account_id,
            expected_revision=revision,
            expected_epoch=epoch,
            credentials={
                "subject": subject,
                "scopes": sorted(SCOPES),
                "tasklist_ids": list(ids),
                "access_token": candidate.access_token,
                "expires_at": candidate.expires_at,
            },
        )
        bound = manager.load(account_id)
        if (
            type(bound) is not GoogleTasksGrant
            or bound.revision != published
            or bound.revision != revision + 1
            or bound.subject != subject
            or bound.tasklist_ids != ids
            or bound.scopes != SCOPES
            or not store.read_connection_current(NAMESPACE, account_id, bound.revision, bound.account_epoch)
        ):
            raise ProviderError("tasks-setup-publication-unverified")
        return {
            "connected": True,
            "revision": bound.revision,
            "list_count": len(ids),
            "expires_at": bound.expires_at,
            "identity_and_list_metadata_verified": True,
            "provider_task_page_read_verified": False,
            "setup_picker_used": pick_lists,
        }
    finally:
        if client is not None:
            client.close()
        lock.close()


def _confirm_initial(review):
    print("VANCE | Google Tasks connection")
    print("Local owner:", review.account_id)
    print("Intended Google email:", review.expected_email)
    if review.pick_lists:
        print(
            "Setup-only list picker will review one bounded metadata catalogue. No task titles, notes or runtime access yet."
        )
    else:
        print("Exact selected task list IDs:", *review.tasklist_ids, sep="\n  ")
    print("Separate requested scopes:", *review.scopes, sep="\n  ")
    print("Locally configured read operations:", *review.operations, sep="\n  ")
    print(
        "Google's read scope covers task lists; VANCE's exact admitted list allowlist is narrower. Decline unexpected permissions. No refresh, writes or local imports."
    )
    if review.replaces_existing:
        print("Saving will replace the existing local Tasks read authorization.")
    return input("Type READ ONLY to open Google consent, or anything else to cancel: ").strip() == "READ ONLY"


def _confirm_picker(review):
    print("VANCE | Private one-time Google Tasks list picker")
    print("Verified intended Google account:", review.verified_email)
    print(
        f"One metadata-only catalogue of at most {review.limit} task lists. No task content. No further page or automatic selection."
    )
    return (
        input(
            "Type LIST READ ONLY to review these bounded list candidates, or anything else to cancel: "
        ).strip()
        == "LIST READ ONLY"
    )


def _print_metadata(row, index=None):
    prefix = f"{index}. " if index is not None else "  "
    title = row.title or "(empty title)"
    if row.title_truncated:
        title += f"â€¦ ({row.title_characters} characters total)"
    print(f"{prefix}{title} [{row.tasklist_id}]")


def _select_lists(review):
    print(
        f"Google returned {len(review.candidates)} list metadata record(s). This is not an account-wide task inventory."
    )
    if review.continuation_reported:
        print("Google reported another page; this catalogue is partial.")
    if not review.candidates:
        print("No selectable list records in this bounded result. Nothing will be saved.")
        return ()
    for index, row in enumerate(review.candidates, 1):
        _print_metadata(row, index)
    answer = input("Type exact row number(s) separated by commas, or Enter to cancel: ").strip()
    if not answer:
        return ()
    if len(answer) > 100 or not re.fullmatch(r"[1-9][0-9]?(?:, *[1-9][0-9]?)*", answer, re.ASCII):
        raise ProviderError("tasks-setup-selection-invalid")
    return tuple(int(value) for value in answer.split(","))


def _confirm_admission(review):
    print("Verified Google email:", review.verified_email)
    print("Verified Google subject:", review.verified_subject)
    print("Exact selected list metadata:")
    for row in review.lists:
        _print_metadata(row)
    print("Authorization expires:", utc(review.expires_at))
    print("No task contents retrieved. This authorizes exact list reads only, never writes or local imports.")
    return (
        input("Type CONNECT to save this exact local grant, or anything else to cancel: ").strip()
        == "CONNECT"
    )


def _tasklist_arg(value):
    try:
        return tasklist_id(value, argument=True)
    except ProviderError:
        raise argparse.ArgumentTypeError(
            "Expected a supported literal task list ID, not a name, URL or @default alias"
        ) from None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Explicit owner-local Google Tasks PKCE read admission.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--account", required=True)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--tasklist-id", type=_tasklist_arg, action="append")
    choice.add_argument("--pick-task-lists", action="store_true")
    parser.add_argument("--expected-email", required=True)
    parser.add_argument("--replace-existing", action="store_true")
    args = parser.parse_args(argv)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Tasks setup requires a private interactive owner-local terminal.", file=sys.stderr)
        return 1
    from .config import read_config, build_tasks_services

    try:
        config = read_config(args.config)
        profile = config.get("google_tasks")
        if (
            type(profile) is not dict
            or profile.get("enabled") is not True
            or type(profile.get("operations")) is not list
            or not profile["operations"]
            or any(type(item) is not str or item not in OPERATIONS for item in profile["operations"])
            or len(set(profile["operations"])) != len(profile["operations"])
            or not re.fullmatch(
                r"VANCE_GOOGLE_TASKS_[A-Z0-9_]*ENCRYPTION_KEY", profile.get("encryption_key_env", "")
            )
        ):
            raise ProviderError("tasks-setup-profile-unavailable")
        client = Path(profile["client_secrets_file"])
        if not client.is_absolute():
            raise ProviderError("tasks-oauth-client-invalid")
        for peer in (
            "google",
            "google_workspace",
            "google_sheets",
            "google_contacts",
            "google_slides",
            "google_classroom",
            "google_forms",
            "google_chat",
        ):
            other = config.get(peer, {}).get("client_secrets_file")
            if other and (args.config.resolve().parent / Path(other)).resolve() == client.resolve():
                raise ProviderError("tasks-setup-client-not-independent")
        assert_classroom_peer_config(config, "google_tasks")
        path = Path(config["state_directory"]) / "pilot.sqlite3"
        if not path.is_file():
            raise ProviderError("tasks-setup-owner-store-unavailable")
        store = Store(path)
        manager, _, offered = build_tasks_services(config, store)
        if manager is None or set(offered) != set(profile["operations"]):
            raise ProviderError("tasks-setup-profile-unavailable")

        def acquire(review):
            desktop = load_client(client, profile="tasks")
            assert_classroom_peer_config(config, "google_tasks", own_client_id=desktop.client_id)
            proof = await_consent(desktop, review.expected_email, profile="tasks")
            return exchange(desktop, proof, clock=store.clock, profile="tasks")

        picker = (
            {"pick_lists": True, "confirm_picker": _confirm_picker, "select_lists": _select_lists}
            if args.pick_task_lists
            else {}
        )
        result = setup_owner_tasks(
            store,
            manager,
            args.account,
            tuple(args.tasklist_id or ()),
            args.expected_email,
            confirm_initial=_confirm_initial,
            acquire_candidate=acquire,
            confirm_admission=_confirm_admission,
            operations=tuple(offered),
            replace_existing=args.replace_existing,
            **picker,
        )
    except (EOFError, KeyboardInterrupt):
        print(
            "Tasks setup cancelled. Google consent may exist independently of local admission.",
            file=sys.stderr,
        )
        return 1
    except ProviderError as error:
        code = (
            error.code
            if type(error.code) is str
            and re.fullmatch(r"(?:tasks|read-grant|permission|google-oauth)-[a-z0-9-]{1,100}", error.code)
            else "tasks-setup-unverified"
        )
        print("Tasks setup not confirmed:", code, file=sys.stderr)
        print(
            "Google authorization may exist independently of local publication; inspect your Google account before retrying.",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        print("Tasks setup configuration unavailable or invalid.", file=sys.stderr)
        return 1
    print(f"Saved local Google Tasks read authorization for {result['list_count']} exact list(s).")
    print(
        "Identity and list metadata verified; actual task pages and handset delivery remain separate tests. No task imported or modified."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
