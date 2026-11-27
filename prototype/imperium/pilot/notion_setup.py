"""Explicit local owner provisioning for the narrow Notion read grant.

Not reachable from assistant actions. No token pasted into chat, argument
list or browser output. The host operator performs two separate reviews:
consent setup (capability/page scope) and verified exact identity/page
admission. The latter is rechecked before the protected CAS publication.
"""

import argparse
from dataclasses import dataclass
import math
import os
from pathlib import Path
import re
import sys
import time

from .config import build_notion_services, read_config
from .contracts import ProviderError
from .notion_oauth import OAuthClient, TokenCandidate, await_consent, exchange, redirect_port
from .notion_provider import (
    API,
    USER_URL,
    NAMESPACE,
    SCOPES,
    PAGE_READ,
    MAX_PAGES,
    NotionGrant,
    NotionReadConnector,
    _page_metadata,
    page_id,
)
from .store import Store, utc
from .supervision import RuntimeLock

DEFAULT_HOURS = 24
MAX_HOURS = 168
REVIEW_SECONDS = 180.0
VERIFY_SECONDS = 90.0
_ENV_ID = re.compile(r"VANCE_NOTION_[A-Z0-9_]*CLIENT_ID\Z")
_ENV_SECRET = re.compile(r"VANCE_NOTION_[A-Z0-9_]*CLIENT_SECRET\Z")
_ENV_KEY = re.compile(r"VANCE_NOTION_[A-Z0-9_]*ENCRYPTION_KEY\Z")
_ACCOUNT = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


@dataclass(frozen=True)
class InitialReview:
    account_id: str
    page_ids: tuple[str, ...]
    local_hours: int
    redirect_uri: str
    replaces_existing: bool


@dataclass(frozen=True)
class AdmissionReview:
    account_id: str
    bot_id: str
    workspace_id: str
    oauth_owner_id: str
    page_ids: tuple[str, ...]
    expires_at: float
    replaces_existing: bool


def _profile(config):
    profile = config.get("notion")
    if (
        type(profile) is not dict
        or profile.get("enabled") is not True
        or profile.get("operations") != [PAGE_READ]
    ):
        raise ProviderError("notion-setup-profile-unavailable")
    for field, pattern in (
        ("oauth_client_id_env", _ENV_ID),
        ("oauth_client_secret_env", _ENV_SECRET),
        ("encryption_key_env", _ENV_KEY),
    ):
        name = profile.get(field)
        if type(name) is not str or not pattern.fullmatch(name):
            raise ProviderError("notion-setup-secret-reference-invalid")
    redirect_port(profile.get("oauth_redirect_uri"))
    return dict(profile)


def _client(profile, environment=None):
    environment = os.environ if environment is None else environment
    try:
        client_id = environment[profile["oauth_client_id_env"]]
        client_secret = environment[profile["oauth_client_secret_env"]]
    except KeyError:
        raise ProviderError("notion-setup-client-unavailable") from None
    if not client_id or not client_secret or client_id == client_secret:
        raise ProviderError("notion-setup-client-unavailable")
    return OAuthClient(page_id(client_id), profile["oauth_redirect_uri"], client_secret)


def _requested_pages(values):
    if type(values) not in (list, tuple) or not 1 <= len(values) <= MAX_PAGES:
        raise ProviderError("notion-setup-pages-invalid")
    try:
        pages = tuple(sorted(page_id(item, argument=True) for item in values))
    except ProviderError:
        raise ProviderError("notion-setup-pages-invalid") from None
    if len(set(pages)) != len(pages):
        raise ProviderError("notion-setup-pages-invalid")
    return pages


def _owner(store, account_id):
    if type(account_id) is not str or not _ACCOUNT.fullmatch(account_id):
        raise ProviderError("notion-setup-owner-unavailable")
    try:
        account = store.account(account_id)
    except (ValueError, OSError):
        raise ProviderError("notion-setup-owner-unavailable") from None
    if not account["enabled"] or not account["provisioned"] or account["sms_provider"] == "local":
        raise ProviderError("notion-setup-owner-unavailable")
    return account


def _verify_exact(candidate, grant, authorized, *, session=None, clock=time.time, monotonic=time.monotonic):
    """Verify only the exact shared page metadata, never discover/read page contents."""
    connector = NotionReadConnector(
        grant.account_id,
        grant.subject,
        grant.revision,
        grant.account_epoch,
        lambda account: grant if account == grant.account_id else None,
        session=session,
        clock=clock,
        monotonic=monotonic,
    )
    deadline = monotonic() + VERIFY_SECONDS

    def identity():
        # Reuse the read adapter's strict fixed HTTP, response bound, grant
        # fences and identity shape. Public OAuth owner identity may be a
        # partial user object when the connection has no user-data capability.
        value, _ = connector._get(USER_URL, grant, SCOPES, authorized, deadline)
        bot = value.get("bot")
        owner = bot.get("owner") if type(bot) is dict else None
        user = owner.get("user") if type(owner) is dict else None
        if (
            value.get("object") != "user"
            or value.get("type") != "bot"
            or page_id(value.get("id")) != candidate.bot_id
            or type(bot) is not dict
            or page_id(bot.get("workspace_id")) != candidate.workspace_id
            or type(owner) is not dict
            or owner.get("type") != "user"
            or type(user) is not dict
            or user.get("object") != "user"
            or user.get("type") not in (None, "person")
            or page_id(user.get("id")) != candidate.oauth_owner_id
        ):
            raise ProviderError("notion-setup-identity-mismatch")

    try:
        identity()
        for selected in grant.page_ids:
            value, _ = connector._get(API + "/pages/" + selected, grant, SCOPES, authorized, deadline)
            _page_metadata(value, selected)
        identity()
        connector._checkpoint(SCOPES, authorized, deadline, grant)
    finally:
        connector.close()


def setup_owner_notion(
    config,
    store,
    account_id,
    pages,
    *,
    confirm_initial,
    confirm_admission,
    replace_existing=False,
    local_hours=DEFAULT_HOURS,
    consent=await_consent,
    token_exchange=exchange,
    session=None,
    monotonic=time.monotonic,
):
    """Host setup only; explicit callback reviews return exact True to proceed.

    This function acquires the same worker exclusion lock as Studio. It does
    not reconfigure/enable the owner, run a worker, use carrier transport or
    invoke ordinary model capabilities. The optional transport is for fixture
    testing via a strict local mapping of official API requests.
    """
    profile = _profile(config)
    pages = _requested_pages(pages)
    if (
        type(local_hours) is not int
        or not 1 <= local_hours <= MAX_HOURS
        or type(replace_existing) is not bool
    ):
        raise ProviderError("notion-setup-expiry-invalid")
    state = Path(config["state_directory"]).resolve()
    if Path(store.path).resolve() != state / "pilot.sqlite3":
        raise ProviderError("notion-setup-store-mismatch")
    lock = RuntimeLock(state / "runtime/worker.lock")
    if not lock.claim():
        raise ProviderError("notion-setup-owner-worker-active")
    try:
        account = _owner(store, account_id)
        manager, _, offered = build_notion_services(config, store)
        if manager is None or set(offered) != {PAGE_READ}:
            raise ProviderError("notion-setup-profile-unavailable")
        status = manager.status(account_id)
        revision = manager.revision(account_id)
        epoch = store.read_admission_epoch(NAMESPACE, account_id)
        if status.get("reason") not in {
            "not-connected",
            "connected",
            "revoked",
            "expired",
            "owner-epoch-changed",
        }:
            raise ProviderError("notion-setup-connection-unavailable")
        if type(epoch) is not int or epoch < 0 or type(revision) is not int or revision < 0:
            raise ProviderError("notion-setup-owner-unavailable")
        with store.read_db() as db:
            mirror = Store._read_connection(db, NAMESPACE, account_id)
            if (mirror["revision"] if mirror else 0) != revision:
                raise ProviderError("notion-setup-connection-unavailable")
        existing = status.get("connected") is True
        if existing and not store.read_connection_current(NAMESPACE, account_id, revision, epoch):
            raise ProviderError("notion-setup-connection-unavailable")
        if existing and not replace_existing:
            raise ProviderError("notion-setup-explicit-replacement-required")
        account_epoch = account["epoch"]

        def current():
            try:
                return (
                    _owner(store, account_id)["epoch"] == account_epoch
                    and store.read_admission_epoch(NAMESPACE, account_id) == epoch
                    and manager.revision(account_id) == revision
                )
            except (ProviderError, OSError, ValueError):
                return False

        client = _client(profile)
        if (
            confirm_initial(
                InitialReview(account_id, pages, local_hours, profile["oauth_redirect_uri"], existing)
            )
            is not True
        ):
            raise ProviderError("notion-setup-cancelled")
        if not current():
            raise ProviderError("notion-setup-connection-changed")
        code = consent(client)
        if not current():
            raise ProviderError("notion-setup-connection-changed")
        candidate = token_exchange(client, code, session=session, clock=store.clock)
        code = None
        if type(candidate) is not TokenCandidate or not current():
            raise ProviderError("notion-setup-connection-changed")
        now = store.clock()
        expiry = now + local_hours * 3600
        if candidate.provider_expiry is not None:
            expiry = min(expiry, candidate.provider_expiry)
        if (
            type(now) not in (int, float)
            or not math.isfinite(now)
            or not math.isfinite(expiry)
            or expiry <= now
        ):
            raise ProviderError("notion-setup-expiry-invalid")
        # This temporary local grant is never persisted. Its only use is
        # identity/exact page verification, with the expected real admission
        # revision/epoch and current host checks. No assistant sees the token.
        grant = NotionGrant(
            NAMESPACE,
            account_id,
            candidate.bot_id,
            revision + 1,
            epoch,
            SCOPES,
            candidate.workspace_id,
            pages,
            candidate.access_token,
            expiry,
        )
        _verify_exact(candidate, grant, current, session=session, clock=store.clock, monotonic=monotonic)
        review = AdmissionReview(
            account_id,
            candidate.bot_id,
            candidate.workspace_id,
            candidate.oauth_owner_id,
            pages,
            expiry,
            existing,
        )
        review_deadline = monotonic() + REVIEW_SECONDS
        if confirm_admission(review) is not True:
            raise ProviderError("notion-setup-cancelled-after-consent")
        if not current() or monotonic() >= review_deadline:
            raise ProviderError("notion-setup-connection-changed")
        _verify_exact(
            candidate,
            grant,
            lambda: current() and monotonic() < review_deadline,
            session=session,
            clock=store.clock,
            monotonic=monotonic,
        )
        if not current() or monotonic() >= review_deadline or store.clock() >= expiry:
            raise ProviderError("notion-setup-connection-changed")
        published = manager.publish(
            account_id,
            expected_revision=revision,
            expected_epoch=epoch,
            credentials={
                "subject": candidate.bot_id,
                "workspace_id": candidate.workspace_id,
                "page_ids": list(pages),
                "scopes": sorted(SCOPES),
                "access_token": candidate.access_token,
                "expires_at": expiry,
            },
        )
        bound = manager.load(account_id)
        if (
            bound is None
            or bound.revision != published
            or bound.revision != revision + 1
            or bound.subject != candidate.bot_id
            or bound.workspace_id != candidate.workspace_id
            or bound.page_ids != pages
            or not store.read_connection_current(NAMESPACE, account_id, bound.revision, bound.account_epoch)
        ):
            raise ProviderError("notion-setup-publication-unverified")
        return {
            "connected": True,
            "revision": bound.revision,
            "page_count": len(pages),
            "expires_at": bound.expires_at,
            "identity_and_page_metadata_verified": True,
            "provider_content_read_verified": False,
            "remote_scope_proven": False,
        }
    finally:
        lock.close()


def _confirm_initial(review):
    print("VANCE | Notion connection")
    print("Local owner:", review.account_id)
    print("Exact selected page IDs:", *review.page_ids, sep="\n  ")
    print("Local authorization duration (hours):", review.local_hours)
    print("Registered provider callback:", review.redirect_uri)
    if review.replaces_existing:
        print("Saving will replace the existing local Notion read authorization.")
    print("Before proceeding, inspect the Notion Developer portal integration settings:")
    print("Read content only; no update/insert, comments, agents, user information or template.")
    print(
        "Notion will open its own browser permission and page picker. Choose only the listed pages; decline unexpected permissions."
    )
    print("VANCE cannot independently prove a token has no write capability.")
    return input("Type READ ONLY to open Notion consent, or anything else to cancel: ").strip() == "READ ONLY"


def _confirm_admission(review):
    print("Identity and exact page metadata verified.")
    print("Notion workspace UUID:", review.workspace_id)
    print("Notion bot UUID:", review.bot_id)
    print("Authorizing Notion user UUID:", review.oauth_owner_id)
    print("Approved direct-read page IDs:", *review.page_ids, sep="\n  ")
    print("Local authorization expires:", utc(review.expires_at))
    print("No page text was read. Review these exact IDs; use the same owner/workspace you intended.")
    return (
        input("Type CONNECT to save this exact local grant, or anything else to cancel: ").strip()
        == "CONNECT"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Explicit local Notion read-only OAuth setup; no assistant/carrier worker."
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument(
        "--page-id",
        action="append",
        required=True,
        help="Exact selected Notion page UUID; repeat for more pages.",
    )
    parser.add_argument("--hours", type=int, default=DEFAULT_HOURS)
    parser.add_argument("--replace-existing", action="store_true")
    args = parser.parse_args(argv)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Notion setup requires an interactive owner-local terminal.", file=sys.stderr)
        return 1
    try:
        config = read_config(args.config)
        path = Path(config["state_directory"]) / "pilot.sqlite3"
        if not path.is_file():
            raise ProviderError("notion-setup-owner-store-unavailable")
        result = setup_owner_notion(
            config,
            Store(path),
            args.account,
            args.page_id,
            confirm_initial=_confirm_initial,
            confirm_admission=_confirm_admission,
            replace_existing=args.replace_existing,
            local_hours=args.hours,
        )
    except (EOFError, KeyboardInterrupt):
        print("Notion setup cancelled. Any remote consent must be managed in Notion.", file=sys.stderr)
        return 1
    except ProviderError as error:
        # Never report raw provider body, callback, credentials or exception arguments.
        if re.fullmatch(r"(?:notion|read-grant|permission|connection)-[a-z0-9-]{1,100}", error.code):
            reason = error.code
        else:
            reason = "notion-setup-unverified"
        print("Notion setup not confirmed:", reason, file=sys.stderr)
        print(
            "A remote consent may exist independently of local publication; inspect the authorized connection in Notion before retrying.",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, KeyError, TypeError):
        print("Notion setup configuration is unavailable or invalid.", file=sys.stderr)
        return 1
    print(f"Saved verified local Notion read authorization for {result['page_count']} exact page(s).")
    print("This verified identity and page metadata only; page text and handset delivery are separate tests.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
