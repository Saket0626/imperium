"""Explicit owner-local connector construction, with no carrier/outbox worker."""

from pathlib import Path

from .config import (
    build_canvas_services,
    build_workspace_services,
    build_github_services,
    configured_provider_capabilities,
    secret,
)
from .contracts import ProviderError
from .engine import Pilot
from .google import EncryptedTokenStore, GoogleConnector
from .read_providers import CANVAS, WORKSPACE, GITHUB


def build_owner_pilot(
    config, store, reasoner, account_id, *, daily_model_calls=0, allow_local_only=False, offline=False
):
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
    if offline:
        # Explicit, credential-free mode. Never instantiate or inspect any
        # saved provider manager; online grants/journals are not changed.
        if not allow_local_only or any(
            config.get(key) for key in ("google", "canvas", "google_workspace", "github")
        ):
            raise ValueError("offline-owner-requires-provider-free-configuration")
        pilot = Pilot(
            store,
            reasoner=reasoner,
            sms_adapter=None,
            daily_model_calls=daily_model_calls,
            owner_offline=True,
        )
        from .offline_owner import runtime_current

        if not runtime_current(pilot):
            raise ValueError("offline-owner-runtime-unavailable")
        pilot.local_reminders_enabled = True
        return pilot
    capabilities = configured_provider_capabilities(config)
    services = (
        (CANVAS, build_canvas_services(config, store)),
        (WORKSPACE, build_workspace_services(config, store)),
        (GITHUB, build_github_services(config, store)),
    )
    external_configured = any(offered for _, (_, _, offered) in services)
    if not capabilities and not external_configured and not allow_local_only:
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

    external_connected = any(read_connected(spec.namespace, manager) for spec, (manager, _, _) in services)
    if not google_connected and not external_connected and not allow_local_only:
        raise ValueError(
            "local-owner-google-not-connected"
            if capabilities and not external_configured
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

    def owner_factory(factory):
        if factory is None:
            return None

        def read(owner, grant):
            if owner != account_id:
                raise ProviderError("local-owner-account-mismatch")
            return factory(owner, grant)

        return read

    read_options = {}
    for spec, (manager, factory, offered) in services:
        read_options.update(
            {
                spec.runtime + "_manager": manager,
                spec.runtime + "_connector": owner_factory(factory),
                spec.runtime + "_capabilities": offered,
            }
        )

    pilot = Pilot(
        store,
        reasoner=reasoner,
        sms_adapter=None,
        connector=connector if token_store is not None else None,
        capabilities=capabilities,
        daily_model_calls=daily_model_calls,
        local_token_store=token_store,
        **read_options,
    )
    pilot.local_reminders_enabled = True
    return pilot
