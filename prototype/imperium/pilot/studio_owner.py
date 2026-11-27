"""Explicit owner-local connector construction, with no carrier/outbox worker."""

from pathlib import Path

from .config import build_canvas_services, build_workspace_services, configured_provider_capabilities, secret
from .contracts import ProviderError
from .engine import Pilot
from .google import EncryptedTokenStore, GoogleConnector


def build_owner_pilot(config, store, reasoner, account_id, *, daily_model_calls=0, allow_local_only=False):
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
    workspace_manager, workspace_factory, workspace_capabilities = build_workspace_services(config, store)
    if not capabilities and not canvas_capabilities and not workspace_capabilities and not allow_local_only:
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

    def read_connected(namespace, read_manager):
        status = read_manager.status(account_id) if read_manager is not None else {}
        return status.get("connected") is True and store.read_connection_current(
            namespace, account_id, status.get("revision"), status.get("epoch")
        )

    canvas_connected = read_connected("canvas", manager)
    workspace_connected = read_connected("google-workspace-read", workspace_manager)
    if not google_connected and not canvas_connected and not workspace_connected and not allow_local_only:
        raise ValueError(
            "local-owner-google-not-connected"
            if capabilities and not canvas_capabilities and not workspace_capabilities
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

    def workspace_connector(owner, grant):
        if owner != account_id or workspace_factory is None:
            raise ProviderError("local-owner-account-mismatch")
        return workspace_factory(owner, grant)

    pilot = Pilot(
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
        workspace_manager=workspace_manager,
        workspace_connector=workspace_connector if workspace_factory is not None else None,
        workspace_capabilities=workspace_capabilities,
    )
    pilot.local_reminders_enabled = True
    return pilot
