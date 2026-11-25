"""Explicit owner-local connector construction, with no carrier/outbox worker."""

from pathlib import Path

from .config import build_canvas_services, configured_provider_capabilities, secret
from .contracts import ProviderError
from .engine import Pilot
from .google import EncryptedTokenStore, GoogleConnector


def build_owner_pilot(config, store, reasoner, account_id, *, daily_model_calls=0):
    """Only the exact reviewed local work path may use this connector.

    Authorization is the already-confirmed enabled/provisioned owner account and
    a saved provider grant unlocked by its protected runtime key. This function
    does not turn on the account, claim anything, send SMS, contact providers,
    or construct a general service worker.
    """
    state = Path(config["state_directory"]).resolve()
    if Path(store.path).resolve() != state / "pilot.sqlite3":
        raise ValueError("local-owner-store-mismatch")
    account = store.account(account_id)
    if not account["enabled"] or not account["provisioned"] or account["sms_provider"] == "local":
        raise ValueError("local-owner-route-not-verified")
    capabilities = configured_provider_capabilities(config)
    manager, canvas_factory, canvas_capabilities = build_canvas_services(config, store)
    if not capabilities and not canvas_capabilities:
        raise ValueError("local-owner-google-not-configured")
    token_store = None
    google_connected = False
    if capabilities:
        token_store = EncryptedTokenStore(
            state / "google",
            secret(config["google"], "encryption_key_env"),
            on_revoke=lambda owner, revision: store.revoke(owner, "google", provider_revision=revision),
        )
        google_connected = store.google_connection_change(account_id) is None and token_store.status(
            account_id
        ).get("connected")
    canvas_connected = manager is not None and manager.status(account_id).get("connected") is True
    if not google_connected and not canvas_connected:
        raise ValueError(
            "local-owner-google-not-connected"
            if capabilities and not canvas_capabilities
            else "local-owner-provider-not-connected"
        )

    def connector(owner):
        if owner != account_id:
            raise ProviderError("local-owner-account-mismatch")
        return GoogleConnector(
            owner,
            token_store,
            connection_ready=lambda: store.google_connection_change(owner) is None,
        )

    def canvas_connector(owner, grant):
        if owner != account_id or canvas_factory is None:
            raise ProviderError("local-owner-account-mismatch")
        return canvas_factory(owner, grant)

    return Pilot(
        store,
        reasoner=reasoner,
        sms_adapter=None,
        connector=connector if token_store is not None else None,
        capabilities=capabilities,
        daily_model_calls=daily_model_calls,
        local_token_store=token_store,
        canvas_manager=manager,
        canvas_connector=canvas_connector if canvas_factory is not None else None,
        canvas_capabilities=canvas_capabilities,
    )
