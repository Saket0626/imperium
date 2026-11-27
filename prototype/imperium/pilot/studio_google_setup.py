"""Explicit interactive reconnection of an existing protected Google grant.

This is a local setup operation, not an assistant tool. The caller must be the
owner-controlled desktop launcher and initiate the existing PKCE consent
flow. No model, transcript or provider content can invoke this function.
"""

from pathlib import Path

from .config import secret
from .contracts import ProviderError
from .google import EncryptedTokenStore, authorize_google, publish_google_connection


def reconnect_existing(config, store, account_id, *, consent=authorize_google):
    """Refresh the same verified Google identity only after interactive consent.

    The launcher holds its normal owner-worker exclusion lock. An existing
    encrypted grant, exact configured state and verified owner route are
    required. This never silently switches the owner to another Google account
    or requests scopes beyond the existing Gmail/Calendar scope set; standard publication retires old
    context and approvals. An initial/different-account connection is a
    separate owner setup operation, not this reconnection.
    """
    state = Path(config["state_directory"]).resolve()
    if Path(store.path).resolve() != state / "pilot.sqlite3":
        raise ProviderError("studio-google-store-mismatch")
    account = store.account(account_id)
    if not account["enabled"] or not account["provisioned"] or account["sms_provider"] == "local":
        raise ProviderError("studio-google-owner-unavailable")
    settings = config.get("google")
    if not isinstance(settings, dict) or not settings.get("client_secrets_file"):
        raise ProviderError("studio-google-consent-not-configured")
    client_file = Path(settings["client_secrets_file"])
    if not client_file.is_file() or not client_file.is_absolute():
        raise ProviderError("studio-google-consent-not-configured")
    tokens = EncryptedTokenStore(
        state / "google",
        secret(settings, "encryption_key_env"),
        on_revoke=lambda owner, revision: store.revoke(owner, "google", provider_revision=revision),
    )
    if store.google_connection_change(account_id) is not None:
        raise ProviderError("google-connection-changing")
    previous = tokens.status(account_id)
    if not previous.get("connected"):
        raise ProviderError("studio-google-existing-identity-unavailable")
    epoch = account["epoch"]

    def publish(record, revision):
        current = store.account(account_id)
        if (
            not current["enabled"]
            or not current["provisioned"]
            or current["epoch"] != epoch
            or revision != previous["revision"]
            or tokens.revision(account_id) != revision
        ):
            raise ProviderError("connection-changed")
        if (
            record.get("subject") != previous["subject"]
            or not isinstance(record.get("email"), str)
            or record["email"].casefold() != previous["email"].casefold()
        ):
            raise ProviderError("google-account-mismatch")
        publish_google_connection(store, tokens, account_id, record, revision)

    consent(account_id, client_file, tokens, expected_email=previous["email"], publish=publish)
    result = tokens.status(account_id)
    if (
        not result.get("connected")
        or result.get("subject") != previous["subject"]
        or result.get("revision") <= previous["revision"]
        or store.google_connection_change(account_id) is not None
    ):
        raise ProviderError("studio-google-reconnect-unverified")
    # Only a sanitized result leaves the setup boundary. A provider resource
    # read is separate acceptance evidence, not implied by the consent result.
    return {"connected": True, "same_identity": True, "provider_read_verified": False}
