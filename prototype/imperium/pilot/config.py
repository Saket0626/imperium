"""Explicit pilot configuration. Credentials are referenced by environment name."""

import base64
import binascii
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import privacy
from .contracts import ProviderError
from .engine import Pilot
from .reasoning import ChatReasoner, UnconfiguredReasoner
from .read_providers import (
    CANVAS,
    GITHUB,
    WORKSPACE,
    NOTION,
    MICROSOFT_TODO,
    SLACK,
    SHEETS,
    CONTACTS,
    TASKS,
    OUTLOOK_MAIL,
    DISCORD,
    DROPBOX,
    SLIDES,
    OUTLOOK_CALENDAR,
    LINEAR,
    ASANA,
    ONEDRIVE,
    CLASSROOM,
    ONENOTE,
    TRELLO,
    GITLAB,
    FORMS,
    CHAT,
    OUTLOOK_CONTACTS,
    TEAMS,
    AIRTABLE,
    TODOIST,
    FIGMA,
    ZOOM,
    HUBSPOT,
    JIRA,
    CALENDLY,
    MIRO,
    MONDAY,
    BOX,
    MASTODON,
    VIMEO,
    SMARTSHEET,
    ZOTERO,
    WRIKE,
    LISTS,
    SENTRY,
    SHIFTS,
    PLANNER,
    YOUTUBE,
    SEARCH_CONSOLE,
    ANALYTICS,
    CONFLUENCE,
    READ_PROVIDERS,
)
from .store import Store
from ..text_channel import TwilioTextAdapter


def read_config(path):
    path = Path(path).resolve()
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if value.get("version") != 1:
        raise ValueError("unsupported-configuration-version")
    state = Path(value.get("state_directory", ".vance"))
    value["state_directory"] = str(state if state.is_absolute() else path.parent / state)
    runtime = value.get("reasoning", {}).get("local_runtime")
    if isinstance(runtime, dict):
        for name in ("executable", "model_file"):
            if name in runtime:
                candidate = Path(runtime[name])
                runtime[name] = str(candidate if candidate.is_absolute() else path.parent / candidate)
    return value


def secret(config, name):
    env_name = config.get(name)
    if not env_name or not os.environ.get(env_name):
        raise ValueError("missing-secret-environment:" + str(env_name or name))
    return os.environ[env_name]


def twilio_client(config):
    from twilio.http.http_client import TwilioHttpClient
    from twilio.rest import Client

    return Client(
        config["account_sid"],
        secret(config, "auth_token_env"),
        http_client=TwilioHttpClient(timeout=15, max_retries=0),
    )


class Adapters:
    requires_bandwidth_request_authorization = True

    def __init__(
        self, store, config, *, local_token_store=None, canvas_manager=None, external_read_managers=None
    ):
        self.store, self.config, self.cache = store, config, {}
        self.clients = []
        self.local_token_store = local_token_store
        self.canvas_manager = canvas_manager
        self.external_read_managers = dict(external_read_managers or {})

    def _check_sms_submission(self, account_id, operation):
        task = self.store.task(operation)
        if task["account_id"] != account_id or task["kind"] != "sms" or task["stage"] != "issuing":
            raise ProviderError("contact-revoked")
        privacy.require_sms_submission(
            self.store,
            self.local_token_store,
            task,
            bandwidth_request=True,
            canvas_manager=self.canvas_manager,
            external_read_managers=self.external_read_managers,
        )

    def handoff_available(self, account):
        """Check local route configuration without opening a connection."""
        limit = self.config.get("limits", {}).get("sms_per_24h", 0)
        provider = account["sms_provider"]
        route = self.config.get(provider, {}).get(account["id"], {})
        account_key = "account_id" if provider == "bandwidth" else "account_sid"
        base = self.config.get("public_base_url", "")
        try:
            origin = urlsplit(base if provider == "bandwidth" else base.rstrip("/"))
        except ValueError:
            return False
        return (
            type(limit) is int
            and limit > 0
            and route.get(account_key) == account["provider_account"]
            and origin.scheme == "https"
            and bool(origin.netloc)
            and not (origin.path or origin.query or origin.fragment or origin.username)
        )

    def close(self):
        for client in self.clients:
            if callable(getattr(client, "close", None)):
                client.close()
            elif client.http_client.session is not None:
                client.http_client.session.close()
        self.clients.clear()
        self.cache.clear()

    def __call__(self, account_id):
        if account_id in self.cache:
            return self.cache[account_id]
        from twilio.base.exceptions import TwilioRestException
        from twilio.request_validator import RequestValidator

        account = self.store.account(account_id)
        if account.get("sms_provider", "twilio") == "bandwidth":
            from .bandwidth import BandwidthAdapter, BandwidthClient

            provider = self.config.get("bandwidth", {}).get(account_id)
            if not provider or provider.get("account_id") != account["provider_account"]:
                raise ValueError("bandwidth-account-not-configured")
            base = urlsplit(self.config.get("public_base_url", ""))
            if (
                base.scheme != "https"
                or not base.netloc
                or base.path
                or base.query
                or base.fragment
                or base.username
            ):
                raise ValueError("public-https-origin-required")
            client = BandwidthClient(
                provider["account_id"],
                secret(provider, "client_id_env"),
                secret(provider, "client_secret_env"),
                submission_observer=lambda operation, record: self.store.record_sms_boundary(
                    account_id, operation, record
                ),
                before_submission=lambda operation: self._check_sms_submission(account_id, operation),
            )
            self.clients.append(client)
            adapter = BandwidthAdapter(
                account=provider["account_id"],
                application=provider["application_id"],
                owner=account["owner"],
                number=account["number"],
                callback_username=secret(provider, "callback_username_env"),
                callback_password=secret(provider, "callback_password_env"),
                client=client,
                acceptance_observer=lambda operation, message_id: self.store.record_sms_boundary(
                    account_id, operation, {"phase": "validated-acceptance", "external_id": message_id}
                ),
            )
            # The configured allowance remains independent of provider trial credit.
            original_send = client.send

            def limited_send(payload):
                limit = self.config.get("limits", {}).get("sms_per_24h", 0)
                with self.store.db() as db:
                    count = db.execute(
                        "SELECT COUNT(*) FROM usage WHERE account_id=? AND provider='bandwidth-attempt' AND created>=?",
                        (account_id, self.store.clock() - 86400),
                    ).fetchone()[0]
                if type(limit) is not int or limit <= 0 or count > limit:
                    raise ProviderError("sms-usage-limit")
                return original_send(payload)

            client.send = limited_send
            self.cache[account_id] = adapter
            return adapter
        provider = self.config.get("twilio", {}).get(account_id)
        if not provider or provider["account_sid"] != account["provider_account"]:
            raise ValueError("twilio-account-not-configured")
        base = self.config.get("public_base_url", "").rstrip("/")
        parts = urlsplit(base)
        if parts.scheme != "https" or not parts.netloc or parts.path or parts.query or parts.fragment:
            raise ValueError("public-https-origin-required")
        client = twilio_client(provider)
        self.clients.append(client)

        def create(**kwargs):
            limit = self.config.get("limits", {}).get("sms_per_24h", 0)
            with self.store.db() as db:
                attempts = db.execute(
                    "SELECT COUNT(*) FROM usage WHERE account_id=? AND provider='twilio-attempt' AND created>=?",
                    (account_id, self.store.clock() - 86400),
                ).fetchone()[0]
            if type(limit) is not int or limit <= 0 or attempts > limit:
                raise ProviderError("sms-usage-limit")
            try:
                return client.messages.create(**kwargs)
            except TwilioRestException as exc:
                if exc.status == 429:
                    raise ProviderError("sms-rate-limited", retryable=True) from None
                if 400 <= exc.status < 500:
                    raise ProviderError("sms-provider-rejected") from None
                raise ProviderError("sms-submission-uncertain", uncertain=True) from None

        adapter = TwilioTextAdapter(
            account=provider["account_sid"],
            user_number=account["owner"],
            service_number=account["number"],
            inbound_url=base + "/sms/" + account_id + "/inbound",
            delivery_url=base + "/sms/" + account_id + "/delivery",
            validate=RequestValidator(secret(provider, "auth_token_env")).validate,
            create=create,
            fetch=lambda sid: client.messages(sid).fetch(),
        )
        self.cache[account_id] = adapter
        return adapter


def configured_provider_capabilities(config):
    """Public provider reference configured for this pilot, independent of account grants."""
    if config.get("google", {}).get("encryption_key_env"):
        from .google import CAPABILITIES

        return CAPABILITIES
    return {}


def configured_canvas_capabilities(config):
    """Explicit opt-in profile; not a claim of a connected account."""
    profile = config.get("canvas", {})
    if type(profile) is not dict:
        raise ValueError("invalid-canvas-profile")
    if profile.get("enabled") is not True:
        return {}
    from .canvas_provider import CAPABILITIES

    operations = profile.get("operations")
    if (
        type(operations) is not list
        or not operations
        or any(type(name) is not str or name not in CAPABILITIES for name in operations)
        or len(operations) != len(set(operations))
        or not profile.get("encryption_key_env")
    ):
        raise ValueError("invalid-canvas-profile")
    if "rbm" in config:
        raise ValueError("canvas-rbm-profile-not-supported")
    return {name: CAPABILITIES[name] for name in operations}


def build_canvas_services(config, store):
    """Build optional Canvas services with the same owner's durable journal.

    No account is activated, grant published or provider request made here.
    """
    capabilities = configured_canvas_capabilities(config)
    if not capabilities:
        return None, None, {}
    from .canvas_connection import CanvasConnectionStore
    from .canvas_provider import CanvasConnector

    state = Path(config["state_directory"]).resolve()
    if Path(store.path).resolve() != state / "pilot.sqlite3":
        raise ValueError("canvas-store-mismatch")
    manager = CanvasConnectionStore(
        state / "canvas",
        secret(config["canvas"], "encryption_key_env"),
        current_epoch=store.canvas_owner_epoch,
        on_change=store.apply_canvas_connection_change,
        clock=store.clock,
    )

    def connector(account_id, grant):
        return CanvasConnector(
            account_id, grant.origin, grant.canvas_user_id, manager.load, clock=store.clock
        )

    return manager, connector, capabilities


def _configured_independent_read_capabilities(config, spec):
    profile = config.get(spec.config_key, {})
    error = "invalid-" + spec.error_prefix + "-profile"
    if type(profile) is not dict:
        raise ValueError(error)
    if profile.get("enabled") is not True:
        return {}
    capabilities = spec.contract().CAPABILITIES
    operations = profile.get("operations")
    key_name = profile.get("encryption_key_env")
    others = ("google", *(provider.config_key for provider in READ_PROVIDERS if provider != spec))
    other_keys = {config.get(provider, {}).get("encryption_key_env") for provider in others}
    if (
        type(operations) is not list
        or not operations
        or any(
            type(name) is not str or name not in spec.operations or name not in capabilities
            for name in operations
        )
        or len(operations) != len(set(operations))
        or type(key_name) is not str
        or not key_name
        or key_name in other_keys
        or (
            spec.metadata_retention == "transient-only"
            and profile.get("metadata_retention") != "transient-only"
        )
    ):
        raise ValueError(error)
    if spec == CHAT:
        client_id = profile.get("client_id")
        if (
            profile.get("account_context") != "workspace-managed"
            or type(client_id) is not str
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}\.apps\.googleusercontent\.com", client_id)
            or not re.fullmatch(r"VANCE_GOOGLE_CHAT_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(
                name in profile
                for name in ("access_token", "refresh_token", "token", "client_secret", "encryption_key")
            )
        ):
            raise ValueError(error)
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref = peer.get("encryption_key_env")
            if (type(ref) is str and ref.casefold() == key_name.casefold()) or peer.get(
                "client_id"
            ) == client_id:
                raise ValueError(error)
    if spec == TEAMS:
        from . import microsoft_teams_provider as teams

        try:
            if (
                any(
                    teams.principal_id(profile.get(name)) != profile.get(name)
                    for name in ("client_id", "tenant_id", "expected_subject")
                )
                or profile["tenant_id"] == teams.PERSONAL_TENANT
            ):
                raise ValueError(error)
        except teams.ProviderError:
            raise ValueError(error) from None
        if not key_name.startswith("VANCE_MICROSOFT_TEAMS_") or not key_name.endswith("ENCRYPTION_KEY"):
            raise ValueError(error)
    if spec == AIRTABLE:
        from .airtable_provider import resource_id

        try:
            if (
                resource_id(profile.get("expected_subject"), "usr") != profile.get("expected_subject")
                or not re.fullmatch(r"VANCE_AIRTABLE_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
                or any(
                    name in profile
                    for name in (
                        "access_token",
                        "refresh_token",
                        "token",
                        "client_secret",
                        "encryption_key",
                        "personal_access_token",
                    )
                )
            ):
                raise ValueError(error)
        except ProviderError:
            raise ValueError(error) from None
        for name, peer in config.items():
            if (
                name != spec.config_key
                and type(peer) is dict
                and type(peer.get("encryption_key_env")) is str
                and peer["encryption_key_env"].casefold() == key_name.casefold()
            ):
                raise ValueError(error)
    if spec == TODOIST:
        from .todoist_provider import todoist_id

        try:
            if todoist_id(profile.get("expected_subject")) != profile.get("expected_subject"):
                raise ValueError(error)
        except ProviderError:
            raise ValueError(error) from None
        if (not re.fullmatch(r"VANCE_TODOIST_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in (
                "access_token", "refresh_token", "token", "client_secret", "encryption_key", "personal_access_token",
            ))
            or any(name != spec.config_key and type(peer) is dict
                   and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == FIGMA:
        from .figma_provider import subject_id

        try:
            subject_id(profile.get("expected_subject"))
        except ProviderError:
            raise ValueError(error) from None
        if (not re.fullmatch(r"VANCE_FIGMA_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in (
                "access_token", "refresh_token", "token", "client_secret", "encryption_key", "personal_access_token", "plan_access_token",
            ))
            or any(name != spec.config_key and type(peer) is dict
                   and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == ZOOM:
        from .zoom_provider import zoom_id

        try:
            zoom_id(profile.get("expected_subject"))
            zoom_id(profile.get("expected_account_id"))
        except ProviderError:
            raise ValueError(error) from None
        if (profile.get("account_context") != "user-managed"
            or not re.fullmatch(r"VANCE_ZOOM_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in (
                "access_token", "refresh_token", "token", "client_secret", "encryption_key", "server_to_server_token", "sdk_key",
            ))
            or any(name != spec.config_key and type(peer) is dict
                   and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == HUBSPOT:
        from .hubspot_provider import subject_id, client_id

        try:
            for field in ("expected_subject", "expected_portal_id", "expected_app_id"):
                subject_id(profile.get(field))
            client_id(profile.get("client_id"))
        except ProviderError:
            raise ValueError(error) from None
        if (profile.get("account_context") != "oauth-installation"
            or not re.fullmatch(r"VANCE_HUBSPOT_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in (
                "access_token", "refresh_token", "token", "client_secret", "encryption_key", "private_app_token",
            ))
            or any(name != spec.config_key and type(peer) is dict
                   and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == JIRA:
        from .jira_provider import subject_id, cloud_id, site_url

        try:
            subject_id(profile.get("expected_subject"))
            cloud_id(profile.get("expected_cloud_id"))
            site_url(profile.get("expected_site_url"))
        except ProviderError:
            raise ValueError(error) from None
        if (profile.get("account_context") != "site-restricted"
            or not re.fullmatch(r"VANCE_JIRA_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in (
                "access_token", "refresh_token", "token", "client_secret", "encryption_key", "api_token", "password",
            ))
            or any(name != spec.config_key and type(peer) is dict
                   and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == CALENDLY:
        from .calendly_provider import subject_id, client_id

        try:
            subject_id(profile.get("expected_subject"))
            subject_id(profile.get("expected_organization_id"))
            client_id(profile.get("client_id"))
        except ProviderError:
            raise ValueError(error) from None
        if (profile.get("account_context") != "scoped-oauth"
            or not re.fullmatch(r"VANCE_CALENDLY_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in (
                "access_token", "refresh_token", "token", "client_secret", "encryption_key", "personal_access_token",
            ))
            or any(name != spec.config_key and type(peer) is dict
                   and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == MIRO:
        from .miro_provider import subject_id

        try:
            subject_id(profile.get("expected_subject"))
            subject_id(profile.get("expected_team_id"))
        except ProviderError:
            raise ValueError(error) from None
        if (profile.get("account_context") != "expiring-user-oauth"
            or not re.fullmatch(r"VANCE_MIRO_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in (
                "access_token", "refresh_token", "token", "client_secret", "encryption_key", "personal_access_token",
            ))
            or any(name != spec.config_key and type(peer) is dict
                   and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == MONDAY:
        from .monday_provider import subject_id

        try:
            subject_id(profile.get("expected_subject"))
            subject_id(profile.get("expected_monday_account_id"))
        except ProviderError:
            raise ValueError(error) from None
        if (profile.get("account_context") != "oauth-2.1"
            or not re.fullmatch(r"VANCE_MONDAY_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in (
                "access_token", "refresh_token", "token", "client_secret", "encryption_key", "personal_access_token", "api_token",
            ))
            or any(name != spec.config_key and type(peer) is dict
                   and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == BOX:
        from .box_provider import subject_id, enterprise_id

        try:
            subject_id(profile.get("expected_subject"))
            enterprise_id(profile["expected_enterprise_id"])
        except (ProviderError, KeyError):
            raise ValueError(error) from None
        if (profile.get("account_context") != "oauth-user"
            or not re.fullmatch(r"VANCE_BOX_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in (
                "access_token", "refresh_token", "token", "client_secret", "encryption_key", "developer_token", "as_user",
            ))
            or any(name != spec.config_key and type(peer) is dict
                   and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == MASTODON:
        from .mastodon_provider import list_id, _matches, _SUBJECT
        pins=("expected_list_id","expected_app_id")
        try:
            if not _matches(profile.get("expected_subject"),_SUBJECT) or any(list_id(profile.get(field))!=profile[field] for field in pins):
                raise ValueError(error)
        except ProviderError:
            raise ValueError(error) from None
        if (profile.get("account_context") != "expiring-owner-oauth"
            or not re.fullmatch(r"VANCE_MASTODON_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "api_key", "client_id", "client_secret", "encryption_key"))):
            raise ValueError(error)
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref = peer.get("encryption_key_env")
            if type(ref) is str and ref.casefold() == key_name.casefold():
                raise ValueError(error)
    if spec == VIMEO:
        from .vimeo_provider import video_id
        pins=("expected_subject","expected_video_id","expected_app_id")
        try:
            if any(video_id(profile.get(field))!=profile[field] for field in pins):
                raise ValueError(error)
        except ProviderError:
            raise ValueError(error) from None
        if (profile.get("account_context") != "expiring-owner-oauth"
            or not re.fullmatch(r"VANCE_VIMEO_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "api_key", "client_secret", "encryption_key"))):
            raise ValueError(error)
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref = peer.get("encryption_key_env")
            if type(ref) is str and ref.casefold() == key_name.casefold():
                raise ValueError(error)
    if spec == SMARTSHEET:
        from .smartsheet_provider import identifier, _CLIENT, HOSTS, _matches
        pins=("expected_subject","expected_smartsheet_account_id","expected_sheet_id","expected_row_id","expected_column_id")
        try:
            if any(identifier(profile.get(field))!=profile[field] for field in pins):
                raise ValueError(error)
        except ProviderError:
            raise ValueError(error) from None
        if (not _matches(profile.get("client_id"), _CLIENT)
            or type(profile.get("api_host")) is not str or profile["api_host"] not in HOSTS
            or profile.get("account_context") != "expiring-owner-oauth"
            or profile.get("existing_business_enterprise_entitlement") is not True
            or not re.fullmatch(r"VANCE_SMARTSHEET_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "api_key", "client_secret", "encryption_key"))):
            raise ValueError(error)
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref, client = peer.get("encryption_key_env"), peer.get("client_id")
            if (type(ref) is str and ref.casefold() == key_name.casefold()) or (type(client) is str and client == profile["client_id"]):
                raise ValueError(error)
    if spec == ZOTERO:
        from .zotero_provider import _SUBJECT, _ID, ITEM_TYPES, _matches
        if (not _matches(profile.get("expected_subject"), _SUBJECT)
            or not _matches(profile.get("expected_item_key"), _ID)
            or type(profile.get("expected_item_type")) is not str or profile["expected_item_type"] not in ITEM_TYPES
            or profile.get("account_context") != "personal-library-read-key"
            or not re.fullmatch(r"VANCE_ZOTERO_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "api_key", "client_secret", "encryption_key"))):
            raise ValueError(error)
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref = peer.get("encryption_key_env")
            if type(ref) is str and ref.casefold() == key_name.casefold():
                raise ValueError(error)
    if spec == WRIKE:
        from .wrike_provider import _SUBJECT, _CLIENT, _ID, HOSTS, _matches
        if (not _matches(profile.get("expected_subject"), _SUBJECT)
            or not _matches(profile.get("expected_wrike_account_id"), _SUBJECT)
            or not _matches(profile.get("client_id"), _CLIENT)
            or not _matches(profile.get("expected_schedule_id"), _ID)
            or type(profile.get("api_host")) is not str or profile["api_host"] not in HOSTS
            or profile.get("account_context") != "expiring-owner-oauth"
            or profile.get("existing_work_schedule_entitlement") is not True
            or not re.fullmatch(r"VANCE_WRIKE_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "client_secret", "encryption_key"))):
            raise ValueError(error)
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref, client = peer.get("encryption_key_env"), peer.get("client_id")
            if (type(ref) is str and ref.casefold() == key_name.casefold()) or (type(client) is str and client == profile["client_id"]):
                raise ValueError(error)
    if spec == LISTS:
        from .microsoft_lists_provider import principal_id, site_id, PERSONAL_TENANT
        pins = ("expected_subject", "tenant_id", "expected_list_id", "client_id")
        try:
            if any(principal_id(profile.get(field)) != profile[field] for field in pins) or site_id(profile.get("expected_site_id")) != profile["expected_site_id"]:
                raise ValueError(error)
        except ProviderError:
            raise ValueError(error) from None
        if (profile["tenant_id"] == PERSONAL_TENANT or profile.get("account_context") != "work-school-delegated"
            or not re.fullmatch(r"VANCE_MICROSOFT_LISTS_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "client_secret", "encryption_key"))):
            raise ValueError(error)
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref, client = peer.get("encryption_key_env"), peer.get("client_id")
            if (type(ref) is str and ref.casefold() == key_name.casefold()) or (type(client) is str and client.casefold() == profile["client_id"]):
                raise ValueError(error)
    if spec == SENTRY:
        from .sentry_provider import resource_id, _CLIENT, REGIONS, _matches
        try:
            resource_id(profile.get("expected_subject"))
            resource_id(profile.get("expected_organization_id"))
        except ProviderError:
            raise ValueError(error) from None
        if (profile.get("account_context") != "oauth-org-scoped"
            or type(profile.get("region")) is not str or profile["region"] not in REGIONS
            or not _matches(profile.get("client_id"), _CLIENT)
            or not re.fullmatch(r"VANCE_SENTRY_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "client_secret", "encryption_key"))):
            raise ValueError(error)
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref = peer.get("encryption_key_env")
            if (type(ref) is str and ref.casefold() == key_name.casefold()) or peer.get("client_id") == profile["client_id"]:
                raise ValueError(error)
    if spec == SHIFTS:
        from .microsoft_shifts_provider import principal_id, PERSONAL_TENANT, ENTITLEMENT
        pins = ("expected_subject", "tenant_id", "expected_team_id", "client_id")
        try:
            if any(principal_id(profile.get(field)) != profile[field] for field in pins):
                raise ValueError(error)
        except ProviderError:
            raise ValueError(error) from None
        if (profile["tenant_id"] == PERSONAL_TENANT or profile.get("account_context") != "work-school-delegated"
            or profile.get("entitlement") != ENTITLEMENT
            or not re.fullmatch(r"VANCE_MICROSOFT_SHIFTS_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "client_secret", "encryption_key"))):
            raise ValueError(error)
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref, client = peer.get("encryption_key_env"), peer.get("client_id")
            if (type(ref) is str and ref.casefold() == key_name.casefold()) or (type(client) is str and client.casefold() == profile["client_id"]):
                raise ValueError(error)
    if spec == PLANNER:
        from .microsoft_planner_provider import principal_id, PERSONAL_TENANT
        pins = ("expected_subject", "tenant_id", "expected_group_id", "client_id")
        try:
            if any(principal_id(profile.get(field)) != profile[field] for field in pins):
                raise ValueError(error)
        except ProviderError:
            raise ValueError(error) from None
        if (profile["tenant_id"] == PERSONAL_TENANT or profile.get("account_context") != "work-school-delegated"
            or not re.fullmatch(r"VANCE_MICROSOFT_PLANNER_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "client_secret", "encryption_key"))):
            raise ValueError(error)
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref, client = peer.get("encryption_key_env"), peer.get("client_id")
            if (type(ref) is str and ref.casefold() == key_name.casefold()) or (type(client) is str and client.casefold() == profile["client_id"]):
                raise ValueError(error)
    if spec == YOUTUBE:
        from .youtube_provider import _SUBJECT, _CHANNEL
        if (type(profile.get("expected_subject")) is not str or not _SUBJECT.fullmatch(profile["expected_subject"])
            or type(profile.get("expected_channel_id")) is not str or not _CHANNEL.fullmatch(profile["expected_channel_id"])
            or profile.get("account_context") != "youtube-readonly-oauth"
            or not re.fullmatch(r"VANCE_YOUTUBE_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "client_secret", "encryption_key"))
            or any(name != spec.config_key and type(peer) is dict and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == SEARCH_CONSOLE:
        from .google_search_console_provider import _SUBJECT
        if (type(profile.get("expected_subject")) is not str or not _SUBJECT.fullmatch(profile["expected_subject"])
            or profile.get("account_context") != "search-console-readonly-oauth"
            or not re.fullmatch(r"VANCE_GOOGLE_SEARCH_CONSOLE_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "client_secret", "encryption_key"))
            or any(name != spec.config_key and type(peer) is dict and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == ANALYTICS:
        from .google_analytics_provider import _SUBJECT, _ID

        if (type(profile.get("expected_subject")) is not str or not _SUBJECT.fullmatch(profile["expected_subject"])
            or type(profile.get("expected_analytics_account_id")) is not str or not _ID.fullmatch(profile["expected_analytics_account_id"])
            or profile.get("account_context") != "analytics-readonly-oauth"
            or not re.fullmatch(r"VANCE_GOOGLE_ANALYTICS_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in ("access_token", "refresh_token", "token", "client_secret", "encryption_key"))
            or any(name != spec.config_key and type(peer) is dict and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if spec == CONFLUENCE:
        from .confluence_provider import subject_id, cloud_id, site_url

        try:
            subject_id(profile.get("expected_subject"))
            cloud_id(profile.get("expected_cloud_id"))
            site_url(profile.get("expected_site_url"))
        except ProviderError:
            raise ValueError(error) from None
        if (profile.get("account_context") != "site-restricted"
            or not re.fullmatch(r"VANCE_CONFLUENCE_[A-Z0-9_]*ENCRYPTION_KEY", key_name)
            or any(name in profile for name in (
                "access_token", "refresh_token", "token", "client_secret", "encryption_key", "api_token", "password",
            ))
            or any(name != spec.config_key and type(peer) is dict
                   and type(peer.get("encryption_key_env")) is str
                   and peer["encryption_key_env"].casefold() == key_name.casefold() for name, peer in config.items())):
            raise ValueError(error)
    if "rbm" in config:
        raise ValueError(spec.error_prefix + "-rbm-profile-not-supported")
    return {name: capabilities[name] for name in operations}


def configured_workspace_capabilities(config):
    return _configured_independent_read_capabilities(config, WORKSPACE)


def configured_github_capabilities(config):
    return _configured_independent_read_capabilities(config, GITHUB)


def configured_read_capabilities(config, spec):
    return (
        configured_canvas_capabilities(config)
        if spec == CANVAS
        else _configured_independent_read_capabilities(config, spec)
    )


def configured_notion_capabilities(config):
    return configured_read_capabilities(config, NOTION)


def configured_microsoft_todo_capabilities(config):
    return configured_read_capabilities(config, MICROSOFT_TODO)


def configured_slack_capabilities(config):
    return configured_read_capabilities(config, SLACK)


def configured_sheets_capabilities(config):
    return configured_read_capabilities(config, SHEETS)


def configured_contacts_capabilities(config):
    return configured_read_capabilities(config, CONTACTS)


def configured_tasks_capabilities(config):
    return configured_read_capabilities(config, TASKS)


def configured_outlook_mail_capabilities(config):
    return configured_read_capabilities(config, OUTLOOK_MAIL)


def configured_discord_capabilities(config):
    return configured_read_capabilities(config, DISCORD)


def configured_dropbox_capabilities(config):
    return configured_read_capabilities(config, DROPBOX)


def configured_slides_capabilities(config):
    return configured_read_capabilities(config, SLIDES)


def configured_outlook_calendar_capabilities(config):
    return configured_read_capabilities(config, OUTLOOK_CALENDAR)


def configured_linear_capabilities(config):
    return configured_read_capabilities(config, LINEAR)


def configured_asana_capabilities(config):
    return configured_read_capabilities(config, ASANA)


def configured_onedrive_capabilities(config):
    return configured_read_capabilities(config, ONEDRIVE)


def configured_classroom_capabilities(config):
    return configured_read_capabilities(config, CLASSROOM)


def configured_onenote_capabilities(config):
    return configured_read_capabilities(config, ONENOTE)


def configured_trello_capabilities(config):
    return configured_read_capabilities(config, TRELLO)


def configured_gitlab_capabilities(config):
    return configured_read_capabilities(config, GITLAB)


def configured_chat_capabilities(config):
    return configured_read_capabilities(config, CHAT)


def configured_forms_capabilities(config):
    return configured_read_capabilities(config, FORMS)


def configured_microsoft_teams_capabilities(config):
    return configured_read_capabilities(config, TEAMS)


def configured_outlook_contacts_capabilities(config):
    return configured_read_capabilities(config, OUTLOOK_CONTACTS)


def configured_airtable_capabilities(config):
    return configured_read_capabilities(config, AIRTABLE)


def _build_independent_read_services(config, store, spec):
    """Separate optional read services; no provider traffic or consent."""
    capabilities = _configured_independent_read_capabilities(config, spec)
    if not capabilities:
        return None, None, {}
    state = Path(config["state_directory"]).resolve()
    if Path(store.path).resolve() != state / "pilot.sqlite3":
        raise ValueError(spec.error_prefix + "-store-mismatch")
    key = secret(config[spec.config_key], "encryption_key_env")
    for provider in ("google", *(item.config_key for item in READ_PROVIDERS if item != spec)):
        other_env = config.get(provider, {}).get("encryption_key_env")
        if other_env and os.environ.get(other_env) == key:
            raise ValueError(spec.error_prefix + "-key-not-independent")
    if spec in (CHAT, AIRTABLE, ANALYTICS, SEARCH_CONSOLE, YOUTUBE, PLANNER, SENTRY, LISTS, WRIKE, ZOTERO, SMARTSHEET, VIMEO, MASTODON, SHIFTS):
        for name, peer in config.items():
            if name == spec.config_key or type(peer) is not dict:
                continue
            ref = peer.get("encryption_key_env")
            peer_key = os.environ.get(ref) if type(ref) is str else None
            if peer_key == key:
                raise ValueError(spec.error_prefix + "-key-not-independent")
            if spec in (AIRTABLE, TODOIST, FIGMA, ZOOM, HUBSPOT, JIRA, CALENDLY, MIRO, MONDAY, BOX, CONFLUENCE, ANALYTICS, SEARCH_CONSOLE, YOUTUBE, PLANNER, SENTRY, LISTS, WRIKE, ZOTERO, SMARTSHEET, VIMEO, MASTODON, SHIFTS) and peer_key:
                try:
                    equal = base64.urlsafe_b64decode(peer_key) == base64.urlsafe_b64decode(key)
                except (ValueError, binascii.Error):
                    equal = False
                if equal:
                    raise ValueError(spec.error_prefix + "-key-not-independent")
    manager = spec.connection_store()(
        state / spec.config_key.replace("_", "-"),
        key,
        current_epoch=lambda account: store.read_admission_epoch(spec.namespace, account),
        on_change=store.apply_external_read_connection_change,
        clock=store.clock,
    )
    connector_class = getattr(spec.contract(), spec.connector)

    def connector(account_id, grant):
        if spec == TEAMS and (
            grant.subject != config[spec.config_key]["expected_subject"]
            or grant.tenant_id != config[spec.config_key]["tenant_id"]
        ):
            raise ValueError("microsoft-teams-configured-identity-mismatch")
        if spec == AIRTABLE and grant.subject != config[spec.config_key]["expected_subject"]:
            raise ValueError("airtable-configured-identity-mismatch")
        if spec == TODOIST and grant.subject != config[spec.config_key]["expected_subject"]:
            raise ValueError("todoist-configured-identity-mismatch")
        if spec == FIGMA and grant.subject != config[spec.config_key]["expected_subject"]:
            raise ValueError("figma-configured-identity-mismatch")
        if spec == ZOOM and (grant.subject != config[spec.config_key]["expected_subject"]
            or grant.zoom_account_id != config[spec.config_key]["expected_account_id"]):
            raise ValueError("zoom-configured-identity-mismatch")
        if spec == HUBSPOT and any(getattr(grant, attr) != config[spec.config_key][field]
            for attr, field in (("subject", "expected_subject"), ("portal_id", "expected_portal_id"),
                                ("app_id", "expected_app_id"), ("client_id", "client_id"))):
            raise ValueError("hubspot-configured-identity-mismatch")
        if spec == JIRA and any(getattr(grant, attr) != config[spec.config_key][field]
            for attr, field in (("subject", "expected_subject"), ("cloud_id", "expected_cloud_id"),
                                ("site_url", "expected_site_url"), ("grant_context", "account_context"))):
            raise ValueError("jira-configured-identity-mismatch")
        if spec == CALENDLY and any(getattr(grant, attr) != config[spec.config_key][field]
            for attr, field in (("subject", "expected_subject"), ("organization_id", "expected_organization_id"),
                                ("client_id", "client_id"))):
            raise ValueError("calendly-configured-identity-mismatch")
        if spec == MIRO and any(getattr(grant, attr) != config[spec.config_key][field]
            for attr, field in (("subject", "expected_subject"), ("team_id", "expected_team_id"),
                                ("grant_context", "account_context"))):
            raise ValueError("miro-configured-identity-mismatch")
        if spec == MONDAY and any(getattr(grant, attr) != config[spec.config_key][field]
            for attr, field in (("subject", "expected_subject"), ("monday_account_id", "expected_monday_account_id"),
                                ("grant_context", "account_context"))):
            raise ValueError("monday-configured-identity-mismatch")
        if spec == BOX and any(getattr(grant, attr) != config[spec.config_key][field]
            for attr, field in (("subject", "expected_subject"), ("enterprise_id", "expected_enterprise_id"),
                                ("grant_context", "account_context"))):
            raise ValueError("box-configured-identity-mismatch")
        if spec == MASTODON and any(getattr(grant, attr) != config[spec.config_key][field] for attr, field in (("subject", "expected_subject"), ("list_id", "expected_list_id"), ("app_id", "expected_app_id"))):
            raise ValueError("mastodon-configured-identity-mismatch")
        if spec == VIMEO and any(getattr(grant, attr) != config[spec.config_key][field] for attr, field in (("subject", "expected_subject"), ("video_id", "expected_video_id"), ("app_id", "expected_app_id"))):
            raise ValueError("vimeo-configured-identity-mismatch")
        if spec == SMARTSHEET and any(getattr(grant, attr) != config[spec.config_key][field] for attr, field in (("subject", "expected_subject"), ("smartsheet_account_id", "expected_smartsheet_account_id"), ("client_id", "client_id"), ("api_host", "api_host"), ("sheet_id", "expected_sheet_id"), ("row_id", "expected_row_id"), ("column_id", "expected_column_id"))):
            raise ValueError("smartsheet-configured-identity-mismatch")
        if spec == ZOTERO and any(getattr(grant, attr) != config[spec.config_key][field] for attr, field in (("subject", "expected_subject"), ("item_key", "expected_item_key"), ("item_type", "expected_item_type"))):
            raise ValueError("zotero-configured-identity-mismatch")
        if spec == WRIKE and any(getattr(grant, attr) != config[spec.config_key][field] for attr, field in (("subject", "expected_subject"), ("wrike_account_id", "expected_wrike_account_id"), ("client_id", "client_id"), ("api_host", "api_host"), ("schedule_id", "expected_schedule_id"))):
            raise ValueError("wrike-configured-identity-mismatch")
        if spec == LISTS and any(getattr(grant, attr) != config[spec.config_key][field] for attr, field in (("subject", "expected_subject"), ("tenant_id", "tenant_id"), ("site_id", "expected_site_id"), ("list_id", "expected_list_id"), ("client_id", "client_id"))):
            raise ValueError("microsoft-lists-configured-identity-mismatch")
        if spec == SENTRY and any(getattr(grant, attr) != config[spec.config_key][field] for attr, field in (("subject", "expected_subject"), ("organization_id", "expected_organization_id"), ("client_id", "client_id"), ("region", "region"))):
            raise ValueError("sentry-configured-identity-mismatch")
        if spec == SHIFTS and any(getattr(grant, attr) != config[spec.config_key][field] for attr, field in (("subject", "expected_subject"), ("tenant_id", "tenant_id"), ("team_id", "expected_team_id"), ("client_id", "client_id"), ("entitlement", "entitlement"))):
            raise ValueError("microsoft-shifts-configured-identity-mismatch")
        if spec == PLANNER and any(getattr(grant, attr) != config[spec.config_key][field] for attr, field in (("subject", "expected_subject"), ("tenant_id", "tenant_id"), ("group_id", "expected_group_id"), ("client_id", "client_id"))):
            raise ValueError("microsoft-planner-configured-identity-mismatch")
        if spec == YOUTUBE and (grant.subject != config[spec.config_key]["expected_subject"] or grant.channel_id != config[spec.config_key]["expected_channel_id"]):
            raise ValueError("youtube-configured-identity-mismatch")
        if spec == SEARCH_CONSOLE and grant.subject != config[spec.config_key]["expected_subject"]:
            raise ValueError("search-console-configured-identity-mismatch")
        if spec == ANALYTICS and (grant.subject != config[spec.config_key]["expected_subject"] or grant.analytics_account_id != config[spec.config_key]["expected_analytics_account_id"]):
            raise ValueError("analytics-configured-identity-mismatch")
        if spec == CONFLUENCE and any(getattr(grant, attr) != config[spec.config_key][field]
            for attr, field in (("subject", "expected_subject"), ("cloud_id", "expected_cloud_id"),
                                ("site_url", "expected_site_url"), ("grant_context", "account_context"))):
            raise ValueError("confluence-configured-identity-mismatch")
        return connector_class(
            account_id,
            *(getattr(grant, field) for field in spec.connector_identity_fields),
            grant.revision,
            grant.account_epoch,
            manager.load,
            clock=store.clock,
            **({"transient_output": True} if spec.metadata_retention == "transient-only" else {}),
        )

    return manager, connector, capabilities


def build_workspace_services(config, store):
    return _build_independent_read_services(config, store, WORKSPACE)


def build_github_services(config, store):
    return _build_independent_read_services(config, store, GITHUB)


def build_read_services(config, store, spec):
    return (
        build_canvas_services(config, store)
        if spec == CANVAS
        else _build_independent_read_services(config, store, spec)
    )


def build_notion_services(config, store):
    return build_read_services(config, store, NOTION)


def build_microsoft_todo_services(config, store):
    return build_read_services(config, store, MICROSOFT_TODO)


def build_slack_services(config, store):
    return build_read_services(config, store, SLACK)


def build_sheets_services(config, store):
    return build_read_services(config, store, SHEETS)


def build_contacts_services(config, store):
    return build_read_services(config, store, CONTACTS)


def build_tasks_services(config, store):
    return build_read_services(config, store, TASKS)


def build_outlook_mail_services(config, store):
    return build_read_services(config, store, OUTLOOK_MAIL)


def build_discord_services(config, store):
    return build_read_services(config, store, DISCORD)


def build_dropbox_services(config, store):
    return build_read_services(config, store, DROPBOX)


def build_slides_services(config, store):
    return build_read_services(config, store, SLIDES)


def build_outlook_calendar_services(config, store):
    return build_read_services(config, store, OUTLOOK_CALENDAR)


def build_linear_services(config, store):
    return build_read_services(config, store, LINEAR)


def build_asana_services(config, store):
    return build_read_services(config, store, ASANA)


def build_onedrive_services(config, store):
    return build_read_services(config, store, ONEDRIVE)


def build_classroom_services(config, store):
    return build_read_services(config, store, CLASSROOM)


def build_onenote_services(config, store):
    return build_read_services(config, store, ONENOTE)


def build_trello_services(config, store):
    return build_read_services(config, store, TRELLO)


def build_gitlab_services(config, store):
    return build_read_services(config, store, GITLAB)


def build_chat_services(config, store):
    return build_read_services(config, store, CHAT)


def build_forms_services(config, store):
    return build_read_services(config, store, FORMS)


def build_microsoft_teams_services(config, store):
    return build_read_services(config, store, TEAMS)


def build_airtable_services(config, store):
    return build_read_services(config, store, AIRTABLE)


def build_outlook_contacts_services(config, store):
    return build_read_services(config, store, OUTLOOK_CONTACTS)


def build(config, *, with_reasoning=True, rbm_role=None):
    """Build runtime services or an explicit management-only instance.

    Local management does not need the supervisor's private inference key.
    Runtime callers keep the default and must supply every configured secret.
    """
    state = Path(config["state_directory"])
    store = Store(state / "pilot.sqlite3", db_timeout=1 if rbm_role == "ingress" else 10)
    reasoning = config.get("reasoning", {})
    reasoner = UnconfiguredReasoner()
    readiness = None
    slot_idle = None
    if with_reasoning and reasoning.get("endpoint") and reasoning.get("model"):
        from .model_readiness import guard

        model_key = secret(reasoning, "api_key_env") if reasoning.get("api_key_env") else None
        readiness = guard(config, model_key) if reasoning.get("local_runtime") else None
        if readiness is not None:
            from .model_runtime import model_slot_idle

            def owned_slot_idle():
                return model_slot_idle(config)

            slot_idle = owned_slot_idle
        reasoner = ChatReasoner(
            reasoning["endpoint"],
            reasoning["model"],
            api_key=model_key,
            timeout=int(reasoning.get("timeout_seconds", 60)),
            max_tokens=int(reasoning.get("max_tokens", 384)),
            system_message_mode=reasoning.get("system_message_mode", "separate"),
            local_thinking=reasoning.get("local_thinking"),
            readiness=readiness,
        )
    connector, token_store = None, None
    capabilities = configured_provider_capabilities(config) if rbm_role != "ingress" else {}
    if capabilities:
        from .google import EncryptedTokenStore, GoogleConnector

        token_store = EncryptedTokenStore(
            state / "google",
            secret(config["google"], "encryption_key_env"),
            on_revoke=lambda account_id, revision: store.revoke(
                account_id, "google", provider_revision=revision
            ),
        )

        def connector(account_id):
            return GoogleConnector(
                account_id,
                token_store,
                connection_ready=lambda: store.google_connection_change(account_id) is None,
            )

    messages = {}
    if rbm_role is not None and "rbm" in config:
        from .rbm_runtime import channels

        messages = channels(store, config, rbm_role, local_token_store=token_store)
    services = {
        spec: build_read_services(config, store, spec) if rbm_role != "ingress" else (None, None, {})
        for spec in READ_PROVIDERS
    }
    read_options = {
        spec.runtime + "_" + suffix: value
        for spec, service in services.items()
        for suffix, value in zip(("manager", "connector", "capabilities"), service, strict=True)
    }

    return Pilot(
        store,
        reasoner=reasoner,
        sms_adapter=Adapters(
            store,
            config,
            local_token_store=token_store,
            canvas_manager=services[CANVAS][0],
            external_read_managers={
                spec.namespace: manager
                for spec, (manager, _, _) in services.items()
                if spec != CANVAS and manager is not None
            },
        ),
        connector=connector,
        capabilities=capabilities,
        daily_model_calls=int(reasoning.get("daily_call_limit", 0)) if with_reasoning else 0,
        local_token_store=token_store,
        messages=messages,
        stable_model_catalog=readiness is not None,
        model_slot_idle=slot_idle,
        **read_options,
    )


def diagnostics(config):
    """Presence only; never echo configuration, phone numbers, secrets or exception text."""
    model = config.get("reasoning", {})
    result = {
        "public_https_origin_configured": bool(config.get("public_base_url")),
        "reasoning_configured": bool(model.get("endpoint") and model.get("model")),
        "reasoning_call_limit": model.get("daily_call_limit", 0),
        "twilio": {},
        "bandwidth": {},
        "live_acceptance": "unverified",
        "local_model_managed": bool(model.get("local_runtime")),
        "provider_readiness": "configuration-presence-only; no live calls",
    }
    for account_id, provider in config.get("twilio", {}).items():
        result["twilio"][account_id] = {
            "account_sid_configured": bool(provider.get("account_sid")),
            "auth_token_configured": bool(os.environ.get(provider.get("auth_token_env", ""))),
        }
    google = config.get("google", {})
    for account_id, provider in config.get("bandwidth", {}).items():
        result["bandwidth"][account_id] = {
            "account_configured": bool(provider.get("account_id")),
            "application_configured": bool(provider.get("application_id")),
            "secrets_configured": all(
                os.environ.get(provider.get(key, ""))
                for key in (
                    "client_id_env",
                    "client_secret_env",
                    "callback_username_env",
                    "callback_password_env",
                )
            ),
        }
    result["google_key_configured"] = bool(os.environ.get(google.get("encryption_key_env", "")))
    result["google_oauth_client_configured"] = bool(
        google.get("client_secrets_file") and Path(google["client_secrets_file"]).is_file()
    )
    return result
