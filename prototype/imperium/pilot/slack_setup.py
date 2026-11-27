"""Explicit host-only Slack bot consent and exact protected admission.

A trusted HTTPS callback receiver is a required host dependency; this module
does not expose a public endpoint or initiate consent on its own. No
desktop/user-token downgrade, token paste, join, discovery or work writes.
"""

from dataclasses import dataclass
import math
import time

from .contracts import ProviderError
from .slack_connection import SlackConnectionStore
from .slack_oauth import SlackOAuthClient, SlackConsentSession, SlackTokenCandidate, exchange, verify_identity
from .slack_provider import (
    SlackGrant,
    SlackReadConnector,
    NAMESPACE,
    MAX_CHANNELS,
    INFO_PATH,
    _metadata,
    channel_id,
)

REVIEW_SECONDS = 180.0
VERIFY_SECONDS = 60.0
DEFAULT_HOURS = 24
MAX_HOURS = 168


@dataclass(frozen=True)
class InitialReview:
    account_id: str
    app_id: str
    team_id: str
    channel_ids: tuple[str, ...]
    scopes: tuple[str, ...]
    redirect_uri: str
    hours: int
    replaces_existing: bool


@dataclass(frozen=True)
class AdmissionReview:
    account_id: str
    app_id: str
    team_id: str
    bot_user_id: str
    bot_id: str
    channel_ids: tuple[str, ...]
    scopes: tuple[str, ...]
    expires_at: float
    replaces_existing: bool


def _channels(values):
    if type(values) not in (list, tuple) or not 1 <= len(values) <= MAX_CHANNELS:
        raise ProviderError("slack-setup-channels-invalid")
    try:
        channels = tuple(sorted(channel_id(value, argument=True) for value in values))
    except ProviderError:
        raise ProviderError("slack-setup-channels-invalid") from None
    if len(set(channels)) != len(channels):
        raise ProviderError("slack-setup-channels-invalid")
    return channels


def _verify_channels(grant, authorized, *, session=None, clock=time.time, monotonic=time.monotonic):
    """Only exact admitted member-channel metadata; never history/IDs discovery."""
    connector = SlackReadConnector(
        grant.account_id,
        grant.subject,
        grant.team_id,
        grant.bot_id,
        grant.revision,
        grant.account_epoch,
        lambda account: grant if account == grant.account_id else None,
        session=session,
        clock=clock,
        monotonic=monotonic,
    )
    deadline = monotonic() + VERIFY_SECONDS
    try:
        for selected in grant.channel_ids:
            value, _ = connector._request(
                INFO_PATH, grant, grant.scopes, authorized, deadline, params={"channel": selected}
            )
            _metadata(value, selected, grant.team_id)
        connector._identity(grant, grant.scopes, authorized, deadline)
        connector._checkpoint(grant.scopes, authorized, deadline, grant)
    finally:
        connector.close()


def setup_slack_grant(
    client,
    manager,
    account_id,
    channels,
    *,
    current_owner,
    current_epoch,
    confirm_initial,
    receive_callback,
    confirm_admission,
    verify_mirror,
    replace_existing=False,
    local_hours=DEFAULT_HOURS,
    token_exchange=exchange,
    session=None,
    clock=time.time,
    monotonic=time.monotonic,
):
    """Verified admission contract for the owner host, not a general OAuth tool.

    Host must hold the existing worker exclusion lock and authenticate its
    exact local owner/session before calling. current_owner checks the same
    eligible owner/context epoch captured before consent; current_epoch
    returns the current independent Slack admission. verify_mirror checks
    the shared durable connection binding after the protected CAS publish.

    receive_callback receives a private SlackConsentSession. Only a trusted
    HTTPS callback handler may call accept on it with the actual registered
    TLS request; user/model input or a pasted callback URL grants nothing.
    No URL is opened until the host's explicit initial confirmation.
    """
    if (
        type(client) is not SlackOAuthClient
        or type(manager) is not SlackConnectionStore
        or type(local_hours) is not int
        or not 1 <= local_hours <= MAX_HOURS
        or type(replace_existing) is not bool
        or not all(
            callable(item)
            for item in (
                current_owner,
                current_epoch,
                confirm_initial,
                receive_callback,
                confirm_admission,
                verify_mirror,
                clock,
                monotonic,
            )
        )
    ):
        raise ProviderError("slack-setup-invalid")
    channels = _channels(channels)
    if current_owner() is not True:
        raise ProviderError("slack-setup-owner-unavailable")
    epoch = current_epoch()
    revision = manager.revision(account_id)
    status = manager.status(account_id)
    if (
        type(epoch) is not int
        or epoch < 0
        or type(revision) is not int
        or revision < 0
        or status.get("reason")
        not in {"connected", "not-connected", "revoked", "expired", "owner-epoch-changed"}
    ):
        raise ProviderError("slack-setup-connection-unavailable")
    existing = status.get("connected") is True
    if existing and (verify_mirror(revision, epoch) is not True or not replace_existing):
        raise ProviderError("slack-setup-explicit-replacement-required")

    def current():
        try:
            observed = current_epoch()
            return (
                current_owner() is True
                and type(observed) is int
                and observed == epoch
                and manager.revision(account_id) == revision
            )
        except Exception:
            return False

    initial = InitialReview(
        account_id,
        client.app_id,
        client.team_id,
        channels,
        tuple(sorted(client.scopes)),
        client.redirect_uri,
        local_hours,
        existing,
    )
    if confirm_initial(initial) is not True:
        raise ProviderError("slack-setup-cancelled")
    if not current():
        raise ProviderError("slack-setup-connection-changed")
    transaction = SlackConsentSession(client, monotonic=monotonic)
    receive_callback(transaction)
    code = transaction.take_code()
    if not current():
        raise ProviderError("slack-setup-connection-changed")
    candidate = token_exchange(client, code, session=session, clock=clock)
    code = None
    if type(candidate) is not SlackTokenCandidate or not current():
        raise ProviderError("slack-setup-connection-changed")
    if (
        candidate.app_id != client.app_id
        or candidate.team_id != client.team_id
        or candidate.scopes != client.scopes
    ):
        raise ProviderError("slack-setup-identity-mismatch")
    now = clock()
    if type(now) not in (int, float) or not math.isfinite(now):
        raise ProviderError("slack-setup-expiry-invalid")
    expiry = now + local_hours * 3600
    if candidate.provider_expiry is not None:
        expiry = min(expiry, candidate.provider_expiry)
    if not math.isfinite(expiry) or expiry <= now:
        raise ProviderError("slack-setup-expiry-invalid")
    bot_id = verify_identity(candidate, session=session)
    if not current() or clock() >= expiry:
        raise ProviderError("slack-setup-connection-changed")
    grant = SlackGrant(
        NAMESPACE,
        account_id,
        candidate.subject,
        revision + 1,
        epoch,
        candidate.scopes,
        candidate.team_id,
        bot_id,
        channels,
        candidate.access_token,
        expiry,
    )
    _verify_channels(grant, current, session=session, clock=clock, monotonic=monotonic)
    review = AdmissionReview(
        account_id,
        client.app_id,
        candidate.team_id,
        candidate.subject,
        bot_id,
        channels,
        tuple(sorted(client.scopes)),
        expiry,
        existing,
    )
    deadline = monotonic() + REVIEW_SECONDS
    if confirm_admission(review) is not True:
        raise ProviderError("slack-setup-cancelled-after-consent")
    if not current() or monotonic() >= deadline or clock() >= expiry:
        raise ProviderError("slack-setup-connection-changed")
    if verify_identity(candidate, session=session) != bot_id:
        raise ProviderError("slack-setup-identity-mismatch")
    _verify_channels(
        grant, lambda: current() and monotonic() < deadline, session=session, clock=clock, monotonic=monotonic
    )
    if not current() or monotonic() >= deadline or clock() >= expiry:
        raise ProviderError("slack-setup-connection-changed")
    published = manager.publish(
        account_id,
        expected_revision=revision,
        expected_epoch=epoch,
        credentials={
            "subject": candidate.subject,
            "team_id": candidate.team_id,
            "bot_id": bot_id,
            "channel_ids": list(channels),
            "scopes": sorted(candidate.scopes),
            "access_token": candidate.access_token,
            "expires_at": expiry,
        },
    )
    saved = manager.load(account_id)
    if (
        saved is None
        or saved.revision != published
        or saved.revision != revision + 1
        or saved.subject != candidate.subject
        or saved.team_id != candidate.team_id
        or saved.bot_id != bot_id
        or saved.channel_ids != channels
        or saved.scopes != candidate.scopes
        or verify_mirror(saved.revision, saved.account_epoch) is not True
    ):
        raise ProviderError("slack-setup-publication-unverified")
    return {
        "connected": True,
        "revision": saved.revision,
        "channel_count": len(channels),
        "expires_at": saved.expires_at,
        "bot_team_and_exact_public_membership_verified": True,
        "provider_scope_exactly_verified": True,
        "history_read_verified": False,
    }
