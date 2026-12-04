"""Explicit owner-local connector construction, with no carrier/outbox worker."""

from pathlib import Path
import os

from .config import (
    build_read_services,
    configured_provider_capabilities,
    secret,
)
from .contracts import ProviderError
from .engine import Pilot
from .google import EncryptedTokenStore, GoogleConnector
from .read_providers import READ_PROVIDERS


def build_owner_pilot(
    config,
    store,
    reasoner,
    account_id,
    *,
    daily_model_calls=0,
    allow_local_only=False,
    offline=False,
    config_path=None,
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
            config.get(key)
            for key in (
                "google",
                "google_tasks_create",
                "microsoft_todo_create",
                *(spec.config_key for spec in READ_PROVIDERS),
            )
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
    services = tuple((spec, build_read_services(config, store, spec)) for spec in READ_PROVIDERS)
    external_configured = any(offered for _, (_, _, offered) in services)
    create_manager = create_journal = None
    if "google_tasks_create" in config:
        from .google_tasks_create_setup import validate_profile
        from .google_tasks_create_connection import GoogleTasksCreateConnectionStore
        from .google_tasks_create_journal import TaskCreateJournal
        from . import tasks_create_admission

        if config_path is None:
            raise ValueError("tasks-create-profile-path-required")
        validate_profile(config, config_path, checkout_root=Path.cwd())
        key = secret(config["google_tasks_create"], "encryption_key_env")
        directory = state / "google-tasks-create"
        create_manager = GoogleTasksCreateConnectionStore(
            directory,
            key,
            current_epoch=lambda owner: tasks_create_admission.admission_epoch(store, owner),
            on_change=lambda *values: tasks_create_admission.apply_change(store, *values),
            clock=store.clock,
        )
        create_journal = TaskCreateJournal(directory, key)
    todo_manager = todo_journal = todo_profile = None
    if "microsoft_todo_create" in config:
        from .microsoft_todo_create_setup import validate_runtime_profile
        from .microsoft_todo_create_connection import MicrosoftTodoCreateConnectionStore
        from .microsoft_todo_create_journal import TodoCreateJournal
        from . import todo_create_admission
        from .google_tasks_create_setup import _key_material

        todo_profile = validate_runtime_profile(config)
        key = secret(config["microsoft_todo_create"], "encryption_key_env")
        material = _key_material(key)
        if material is None:
            raise ValueError("todo-create-key-unavailable")
        for name in ("google", "google_tasks_create", *(spec.config_key for spec in READ_PROVIDERS)):
            peer = config.get(name)
            if type(peer) is dict and peer.get("enabled", True) is not False:
                ref = peer.get("encryption_key_env")
                if type(ref) is str and _key_material(os.environ.get(ref)) == material:
                    raise ValueError("todo-create-key-not-independent")
        directory = state / "microsoft-todo-create"
        todo_manager = MicrosoftTodoCreateConnectionStore(
            directory,
            key,
            current_epoch=lambda owner: todo_create_admission.admission_epoch(store, owner),
            on_change=lambda *values: todo_create_admission.apply_change(store, *values),
            clock=store.clock,
        )
        todo_journal = TodoCreateJournal(directory, key)
    if (
        not capabilities
        and not external_configured
        and create_manager is None
        and todo_manager is None
        and not allow_local_only
    ):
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
    todo_connected = False
    if todo_manager is not None and todo_profile is not None:
        grant = todo_manager.load(account_id)
        if (
            grant is not None
            and (grant.subject, grant.tenant_id) == (todo_profile.expected_subject, todo_profile.tenant_id)
            and grant.expires_at > store.clock()
        ):
            with store.read_db() as db:
                todo_connected = todo_create_admission.current(
                    db, account_id, {"revision": grant.revision, "admission_epoch": grant.account_epoch}
                )
    if (
        not google_connected
        and not external_connected
        and not todo_connected
        and not allow_local_only
        and not (create_manager and create_manager.load(account_id))
    ):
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
    if token_store is not None and config["google"].get("client_secrets_file"):
        from .studio_google_connect import GoogleChatConsent

        client = config["google"]["client_secrets_file"]
        pilot.google_chat_consent = lambda: GoogleChatConsent(store, token_store, account_id, client)
    if create_manager is not None:
        pilot.tasks_create_owner = account_id
        pilot.tasks_create_manager = create_manager
        pilot.tasks_create_journal = create_journal
    if todo_manager is not None and todo_profile is not None:
        pilot.todo_create_owner = account_id
        pilot.todo_create_manager = todo_manager
        pilot.todo_create_journal = todo_journal
        pilot.todo_create_expected_identity = (todo_profile.expected_subject, todo_profile.tenant_id)
    return pilot
