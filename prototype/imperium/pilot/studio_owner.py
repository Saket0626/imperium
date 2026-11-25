"""Explicit owner-local connector construction, with no carrier/outbox worker."""

from pathlib import Path

from .config import configured_provider_capabilities, secret
from .contracts import ProviderError
from .engine import Pilot
from .google import EncryptedTokenStore, GoogleConnector


def build_owner_pilot(config, store, reasoner, account_id, *, daily_model_calls=0):
    """Only the exact reviewed local work path may use this connector.

    Authorization is the already-confirmed enabled/provisioned owner account and
    the saved Google grant unlocked by the local operator's protected runtime
    key. This function does not turn on the account, claim anything, send SMS,
    contact Google, or construct a general service worker.
    """
    state = Path(config["state_directory"]).resolve()
    if Path(store.path).resolve() != state / "pilot.sqlite3":
        raise ValueError("local-owner-store-mismatch")
    account = store.account(account_id)
    if not account["enabled"] or not account["provisioned"] or account["sms_provider"] == "local":
        raise ValueError("local-owner-route-not-verified")
    capabilities = configured_provider_capabilities(config)
    if not capabilities:
        raise ValueError("local-owner-google-not-configured")
    token_store = EncryptedTokenStore(
        state / "google",
        secret(config["google"], "encryption_key_env"),
        on_revoke=lambda owner, revision: store.revoke(owner, "google", provider_revision=revision),
    )
    if store.google_connection_change(account_id) is not None or not token_store.status(account_id).get(
        "connected"
    ):
        raise ValueError("local-owner-google-not-connected")

    def connector(owner):
        if owner != account_id:
            raise ProviderError("local-owner-account-mismatch")
        return GoogleConnector(
            owner,
            token_store,
            connection_ready=lambda: store.google_connection_change(owner) is None,
        )

    return Pilot(
        store,
        reasoner=reasoner,
        sms_adapter=None,
        connector=connector,
        capabilities=capabilities,
        daily_model_calls=daily_model_calls,
        local_token_store=token_store,
    )
