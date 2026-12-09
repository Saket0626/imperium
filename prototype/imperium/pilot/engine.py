"""Channel-independent conversation, durable tools, schedules and outbox worker."""

from datetime import datetime, timedelta, timezone
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
import json
import math
import re
import sqlite3
import time

from .contracts import Evidence, ProviderError
from .google import GoogleWriteRateLimited, InvalidMailDestination, validate_mail_destination
from .messages import approval_matches_review
from .store import (
    ACTION_EXPIRED_BEFORE_DISPATCH,
    EXACT_REVIEW_COMMAND,
    REVIEW_CONTACT_STALE,
    encode,
    identity,
    utc,
)
from .policy import (
    briefing_categories,
    calendar_briefing_source,
    next_occurrence,
    owner_mail_literals,
    parse_contact_request,
    render_briefing,
    schedule_status,
    temporary_contact_confirmation,
)
from .profiles import (
    MODEL_FAILURE_EVENTS,
    effective_profile,
    is_ending,
    parse_preference_command,
    render_event,
)
from .receipts import render_receipt
from .read_providers import BY_NAMESPACE, BY_PROVIDER, READ_PROVIDERS, read_target
from . import contacts, leads, privacy, public_briefing, revisions
from .work_status import CAPABILITIES as INTERNAL_READ_CAPABILITIES
from .work_status import (
    LATEST_BRIEFING_TOOL,
    UNCONFIRMED_WRITE_DETAIL,
    google_write_issuing,
)


CONNECTOR_ACTION_SLOTS = 2
# Only the currently shipped, fully anchored owner-literal read families.
# A future registry operation must not silently inherit host compilation.
EXACT_OWNER_READ_OPERATIONS = frozenset(
    {
        "tasks.tasklist.get",
        "tasks.tasks.list",
        "people.contact.get",
        "sheets.metadata.get",
        "sheets.range.read",
        "outlook.folder.get",
        "outlook.messages.list",
        "discord.channel.get",
        "discord.messages.list",
        "dropbox.metadata.get",
        "dropbox.folder.list",
        "slides.presentation.get",
        "slides.page.read",
        "outlook-calendar.calendar.get",
        "outlook-calendar.events.list",
        "linear.project.get",
        "linear.issues.list",
        "asana.project.get",
        "asana.tasks.list",
        "onedrive.item.get",
        "onedrive.folder.list",
        "classroom.course.get",
        "classroom.coursework.list",
        "onenote.notebook.get",
        "onenote.section.get",
        "onenote.pages.list",
        "trello.board.get",
        "trello.card.get",
        "gitlab.project.get",
        "gitlab.issues.list",
        "forms.form.get",
        "chat.space.get",
        "outlook-contacts.contact.get",
        "microsoft-teams.channel.get",
        "airtable.records.list",
        "todoist.tasks.list",
        "figma.file.get",
        "hubspot.company.get",
        "jira.issue.get",
        "calendly.event_type.get",
        "miro.board.get",
        "monday.board.get",
        "box.file.get",
        "mastodon.list.get",
        "vimeo.video.get",
        "smartsheet.cell.get",
        "zotero.item.get",
        "wrike.schedule.get",
        "microsoft-lists.list.get",
        "microsoft-lists.item.get",
        "sentry.organization.get",
        "sentry.error_count.get",
        "shifts.shift.get",
        "planner.plan.get",
        "youtube.video.get",
        "search-console.property.get",
        "search-console.performance.get",
        "analytics.property.get",
        "analytics.active_users.get",
        "confluence.page.get",
        "zoom.meetings.list",
    }
)

LOCAL_CAPABILITIES = {
    "reminder.create": {
        "description": "Create one owner reminder at an explicit ISO8601 instant with offset.",
        "mutation": True,
        "parameters": {
            "type": "object",
            "properties": {"at": {"type": "string"}, "text": {"type": "string"}},
            "required": ["at", "text"],
        },
    },
    "briefing.schedule": {
        "description": "Schedule a daily owner briefing at local HH:MM; no real alarm integration.",
        "mutation": True,
        "parameters": {
            "type": "object",
            "properties": {"local_time": {"type": "string"}},
            "required": ["local_time"],
        },
    },
}


def validate_arguments(schema, args):
    """Small closed subset of JSON Schema used by the capability registry."""
    if not isinstance(args, dict) or set(args) - set(schema.get("properties", {})):
        raise ProviderError("invalid-action-arguments")
    if not set(schema.get("required", [])) <= set(args):
        raise ProviderError("missing-action-arguments")
    types: dict[str, type | tuple[type, ...]] = {
        "string": str,
        "object": dict,
        "array": list,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
    }

    def check(expected, value):
        kind = expected.get("type")
        if kind in types and (
            not isinstance(value, types[kind]) or (kind in {"integer", "number"} and type(value) is bool)
        ):
            raise ProviderError("invalid-action-arguments")
        if "enum" in expected and value not in expected["enum"]:
            raise ProviderError("invalid-action-arguments")
        if isinstance(value, str):
            if (
                len(value) < expected.get("minLength", 0)
                or len(value) > expected.get("maxLength", len(value))
                or ("pattern" in expected and not re.search(expected["pattern"], value))
            ):
                raise ProviderError("invalid-action-arguments")
        elif isinstance(value, list):
            if len(value) < expected.get("minItems", 0) or len(value) > expected.get("maxItems", len(value)):
                raise ProviderError("invalid-action-arguments")
            for item in value:
                check(expected.get("items", {}), item)
        elif isinstance(value, dict):
            validate_arguments(expected, value)
        elif type(value) in (int, float):
            if (
                (type(value) is float and not math.isfinite(value))
                or value < expected.get("minimum", value)
                or value > expected.get("maximum", value)
            ):
                raise ProviderError("invalid-action-arguments")

    for key, value in args.items():
        check(schema["properties"][key], value)


class Pilot:
    def __init__(
        self,
        store,
        *,
        reasoner,
        sms_adapter,
        connector=None,
        capabilities=None,
        daily_model_calls=0,
        local_token_store=None,
        messages=None,
        stable_model_catalog=False,
        model_slot_idle=None,
        canvas_manager=None,
        canvas_connector=None,
        canvas_capabilities=None,
        workspace_manager=None,
        workspace_connector=None,
        workspace_capabilities=None,
        github_manager=None,
        github_connector=None,
        github_capabilities=None,
        notion_manager=None,
        notion_connector=None,
        notion_capabilities=None,
        microsoft_todo_manager=None,
        microsoft_todo_connector=None,
        microsoft_todo_capabilities=None,
        slack_manager=None,
        slack_connector=None,
        slack_capabilities=None,
        google_sheets_manager=None,
        google_sheets_connector=None,
        google_sheets_capabilities=None,
        google_contacts_manager=None,
        google_contacts_connector=None,
        google_contacts_capabilities=None,
        google_tasks_manager=None,
        google_tasks_connector=None,
        google_tasks_capabilities=None,
        outlook_mail_manager=None,
        outlook_mail_connector=None,
        outlook_mail_capabilities=None,
        discord_manager=None,
        discord_connector=None,
        discord_capabilities=None,
        dropbox_manager=None,
        dropbox_connector=None,
        dropbox_capabilities=None,
        google_slides_manager=None,
        google_slides_connector=None,
        google_slides_capabilities=None,
        outlook_calendar_manager=None,
        outlook_calendar_connector=None,
        outlook_calendar_capabilities=None,
        linear_manager=None,
        linear_connector=None,
        linear_capabilities=None,
        asana_manager=None,
        asana_connector=None,
        asana_capabilities=None,
        onedrive_manager=None,
        onedrive_connector=None,
        onedrive_capabilities=None,
        google_classroom_manager=None,
        google_classroom_connector=None,
        google_classroom_capabilities=None,
        microsoft_onenote_manager=None,
        microsoft_onenote_connector=None,
        microsoft_onenote_capabilities=None,
        trello_manager=None,
        trello_connector=None,
        trello_capabilities=None,
        gitlab_manager=None,
        gitlab_connector=None,
        gitlab_capabilities=None,
        google_forms_manager=None,
        google_forms_connector=None,
        google_forms_capabilities=None,
        google_chat_manager=None,
        google_chat_connector=None,
        google_chat_capabilities=None,
        microsoft_teams_manager=None,
        microsoft_teams_connector=None,
        microsoft_teams_capabilities=None,
        outlook_contacts_manager=None,
        outlook_contacts_connector=None,
        outlook_contacts_capabilities=None,
        airtable_manager=None,
        airtable_connector=None,
        airtable_capabilities=None,
        todoist_manager=None,
        todoist_connector=None,
        todoist_capabilities=None,
        figma_manager=None,
        figma_connector=None,
        figma_capabilities=None,
        hubspot_manager=None,
        hubspot_connector=None,
        hubspot_capabilities=None,
        jira_manager=None,
        jira_connector=None,
        jira_capabilities=None,
        calendly_manager=None,
        calendly_connector=None,
        calendly_capabilities=None,
        miro_manager=None,
        miro_connector=None,
        miro_capabilities=None,
        monday_manager=None,
        monday_connector=None,
        monday_capabilities=None,
        box_manager=None,
        box_connector=None,
        box_capabilities=None,
        mastodon_manager=None,
        mastodon_connector=None,
        mastodon_capabilities=None,
        vimeo_manager=None,
        vimeo_connector=None,
        vimeo_capabilities=None,
        smartsheet_manager=None,
        smartsheet_connector=None,
        smartsheet_capabilities=None,
        zotero_manager=None,
        zotero_connector=None,
        zotero_capabilities=None,
        wrike_manager=None,
        wrike_connector=None,
        wrike_capabilities=None,
        microsoft_lists_manager=None,
        microsoft_lists_connector=None,
        microsoft_lists_capabilities=None,
        sentry_manager=None,
        sentry_connector=None,
        sentry_capabilities=None,
        shifts_manager=None,
        shifts_connector=None,
        shifts_capabilities=None,
        planner_manager=None,
        planner_connector=None,
        planner_capabilities=None,
        youtube_manager=None,
        youtube_connector=None,
        youtube_capabilities=None,
        search_console_manager=None,
        search_console_connector=None,
        search_console_capabilities=None,
        analytics_manager=None,
        analytics_connector=None,
        analytics_capabilities=None,
        confluence_manager=None,
        confluence_connector=None,
        confluence_capabilities=None,
        zoom_manager=None,
        zoom_connector=None,
        zoom_capabilities=None,
        owner_offline=False,
    ):
        self.store, self.reasoner, self.sms_adapter = store, reasoner, sms_adapter
        self.connector = connector
        self.canvas_manager, self.canvas_connector = canvas_manager, canvas_connector
        self.canvas_capabilities = dict(canvas_capabilities or {})
        self.local_reminders_enabled = False
        self.workspace_manager, self.workspace_connector = workspace_manager, workspace_connector
        self.workspace_capabilities = dict(workspace_capabilities or {})
        self.github_manager, self.github_connector = github_manager, github_connector
        self.github_capabilities = dict(github_capabilities or {})
        self.notion_manager, self.notion_connector = notion_manager, notion_connector
        self.notion_capabilities = dict(notion_capabilities or {})
        self.microsoft_todo_manager, self.microsoft_todo_connector = (
            microsoft_todo_manager,
            microsoft_todo_connector,
        )
        self.microsoft_todo_capabilities = dict(microsoft_todo_capabilities or {})
        self.slack_manager, self.slack_connector = slack_manager, slack_connector
        self.slack_capabilities = dict(slack_capabilities or {})
        self.google_sheets_manager, self.google_sheets_connector = (
            google_sheets_manager,
            google_sheets_connector,
        )
        self.google_sheets_capabilities = dict(google_sheets_capabilities or {})
        self.google_contacts_manager, self.google_contacts_connector = (
            google_contacts_manager,
            google_contacts_connector,
        )
        self.google_contacts_capabilities = dict(google_contacts_capabilities or {})
        self.google_tasks_manager, self.google_tasks_connector = google_tasks_manager, google_tasks_connector
        self.google_tasks_capabilities = dict(google_tasks_capabilities or {})
        self.outlook_mail_manager, self.outlook_mail_connector = outlook_mail_manager, outlook_mail_connector
        self.outlook_mail_capabilities = dict(outlook_mail_capabilities or {})
        self.discord_manager, self.discord_connector = discord_manager, discord_connector
        self.discord_capabilities = dict(discord_capabilities or {})
        self.dropbox_manager, self.dropbox_connector = dropbox_manager, dropbox_connector
        self.dropbox_capabilities = dict(dropbox_capabilities or {})
        self.google_slides_manager, self.google_slides_connector = (
            google_slides_manager,
            google_slides_connector,
        )
        self.google_slides_capabilities = dict(google_slides_capabilities or {})
        self.outlook_calendar_manager, self.outlook_calendar_connector = (
            outlook_calendar_manager,
            outlook_calendar_connector,
        )
        self.outlook_calendar_capabilities = dict(outlook_calendar_capabilities or {})
        self.linear_manager, self.linear_connector = linear_manager, linear_connector
        self.linear_capabilities = dict(linear_capabilities or {})
        self.asana_manager, self.asana_connector = asana_manager, asana_connector
        self.asana_capabilities = dict(asana_capabilities or {})
        self.onedrive_manager, self.onedrive_connector = onedrive_manager, onedrive_connector
        self.onedrive_capabilities = dict(onedrive_capabilities or {})
        self.google_classroom_manager, self.google_classroom_connector = (
            google_classroom_manager,
            google_classroom_connector,
        )
        self.google_classroom_capabilities = dict(google_classroom_capabilities or {})
        self.microsoft_onenote_manager, self.microsoft_onenote_connector = (
            microsoft_onenote_manager,
            microsoft_onenote_connector,
        )
        self.microsoft_onenote_capabilities = dict(microsoft_onenote_capabilities or {})
        self.trello_manager, self.trello_connector = trello_manager, trello_connector
        self.trello_capabilities = dict(trello_capabilities or {})
        self.gitlab_manager, self.gitlab_connector = gitlab_manager, gitlab_connector
        self.gitlab_capabilities = dict(gitlab_capabilities or {})
        self.google_forms_manager, self.google_forms_connector = google_forms_manager, google_forms_connector
        self.google_forms_capabilities = dict(google_forms_capabilities or {})
        self.google_chat_manager, self.google_chat_connector = google_chat_manager, google_chat_connector
        self.google_chat_capabilities = dict(google_chat_capabilities or {})
        self.outlook_contacts_manager, self.outlook_contacts_connector = (
            outlook_contacts_manager,
            outlook_contacts_connector,
        )
        self.outlook_contacts_capabilities = dict(outlook_contacts_capabilities or {})
        self.microsoft_teams_manager, self.microsoft_teams_connector = (
            microsoft_teams_manager,
            microsoft_teams_connector,
        )
        self.microsoft_teams_capabilities = dict(microsoft_teams_capabilities or {})
        self.airtable_manager, self.airtable_connector = airtable_manager, airtable_connector
        self.airtable_capabilities = dict(airtable_capabilities or {})
        self.todoist_manager, self.todoist_connector = todoist_manager, todoist_connector
        self.todoist_capabilities = dict(todoist_capabilities or {})
        self.figma_manager, self.figma_connector = figma_manager, figma_connector
        self.figma_capabilities = dict(figma_capabilities or {})
        self.hubspot_manager, self.hubspot_connector = hubspot_manager, hubspot_connector
        self.hubspot_capabilities = dict(hubspot_capabilities or {})
        self.jira_manager, self.jira_connector = jira_manager, jira_connector
        self.jira_capabilities = dict(jira_capabilities or {})
        self.calendly_manager, self.calendly_connector = calendly_manager, calendly_connector
        self.calendly_capabilities = dict(calendly_capabilities or {})
        self.miro_manager, self.miro_connector = miro_manager, miro_connector
        self.miro_capabilities = dict(miro_capabilities or {})
        self.monday_manager, self.monday_connector = monday_manager, monday_connector
        self.monday_capabilities = dict(monday_capabilities or {})
        self.box_manager, self.box_connector = box_manager, box_connector
        self.box_capabilities = dict(box_capabilities or {})
        self.mastodon_manager, self.mastodon_connector = mastodon_manager, mastodon_connector
        self.mastodon_capabilities = dict(mastodon_capabilities or {})
        self.vimeo_manager, self.vimeo_connector = vimeo_manager, vimeo_connector
        self.vimeo_capabilities = dict(vimeo_capabilities or {})
        self.smartsheet_manager, self.smartsheet_connector = smartsheet_manager, smartsheet_connector
        self.smartsheet_capabilities = dict(smartsheet_capabilities or {})
        self.zotero_manager, self.zotero_connector = zotero_manager, zotero_connector
        self.zotero_capabilities = dict(zotero_capabilities or {})
        self.wrike_manager, self.wrike_connector = wrike_manager, wrike_connector
        self.wrike_capabilities = dict(wrike_capabilities or {})
        self.microsoft_lists_manager, self.microsoft_lists_connector = microsoft_lists_manager, microsoft_lists_connector
        self.microsoft_lists_capabilities = dict(microsoft_lists_capabilities or {})
        self.sentry_manager, self.sentry_connector = sentry_manager, sentry_connector
        self.sentry_capabilities = dict(sentry_capabilities or {})
        self.shifts_manager, self.shifts_connector = shifts_manager, shifts_connector
        self.shifts_capabilities = dict(shifts_capabilities or {})
        self.planner_manager, self.planner_connector = planner_manager, planner_connector
        self.planner_capabilities = dict(planner_capabilities or {})
        self.youtube_manager, self.youtube_connector = youtube_manager, youtube_connector
        self.youtube_capabilities = dict(youtube_capabilities or {})
        self.search_console_manager, self.search_console_connector = search_console_manager, search_console_connector
        self.search_console_capabilities = dict(search_console_capabilities or {})
        self.analytics_manager, self.analytics_connector = analytics_manager, analytics_connector
        self.analytics_capabilities = dict(analytics_capabilities or {})
        self.confluence_manager, self.confluence_connector = confluence_manager, confluence_connector
        self.confluence_capabilities = dict(confluence_capabilities or {})
        self.zoom_manager, self.zoom_connector = zoom_manager, zoom_connector
        self.zoom_capabilities = dict(zoom_capabilities or {})
        self.owner_offline = owner_offline is True
        if self.owner_offline and (
            connector is not None
            or sms_adapter is not None
            or local_token_store is not None
            or messages
            or capabilities
            or any(
                getattr(self, spec.runtime + "_manager") is not None
                or getattr(self, spec.runtime + "_connector") is not None
                or getattr(self, spec.runtime + "_capabilities")
                for spec in READ_PROVIDERS
            )
        ):
            raise ValueError("offline-owner-provider-not-allowed")
        for spec in READ_PROVIDERS:
            _, manager, factory, offered, _ = self._external_profile(spec.namespace)
            if offered:
                known = spec.contract().CAPABILITIES
                if (
                    manager is None
                    or factory is None
                    or any(
                        name not in spec.operations or known.get(name) != contract
                        for name, contract in offered.items()
                    )
                ):
                    raise ValueError("invalid-" + spec.error_prefix + "-profile")
        self.capabilities = (
            dict(capabilities or {})
            | self.external_capabilities
            | LOCAL_CAPABILITIES
            | INTERNAL_READ_CAPABILITIES
        )
        if self.owner_offline:
            self.capabilities = {"reminder.create": LOCAL_CAPABILITIES["reminder.create"]}
        self.daily_model_calls = daily_model_calls
        self.local_token_store = local_token_store
        self.stable_model_catalog = stable_model_catalog
        self.model_slot_idle = model_slot_idle
        self.messages = dict(messages or {})
        if len({channel.route_key for channel in self.messages.values()}) != len(self.messages):
            raise ValueError("duplicate-imessage-route")

    def sync_google_disconnect(self, account_id):
        if self.owner_offline:
            return
        if self.local_token_store is not None:
            revision = self.local_token_store.revoked_revision(account_id)
            if revision is not None:
                self.store.revoke(account_id, "google", provider_revision=revision)
            if self.store.google_connection_change(account_id) is not None:
                from .google import recover_google_connection

                recover_google_connection(self.store, self.local_token_store, account_id)

    def google_reply_current(self, account_id, db):
        return (
            privacy.google_reply_current(db, self.local_token_store, account_id)
            and privacy.canvas_reply_current(db, self.canvas_manager, account_id)
            and privacy.external_read_reply_current(db, self.external_read_managers, account_id)
        )

    def model_capabilities(self, account_id):
        # The established Google and ordinary chat prompt never expands to the
        # entire external catalog. Canvas gets an explicit scoped turn below.
        capabilities = {key: val for key, val in self.capabilities.items() if read_target(key) is None}
        if self.local_token_store is not None and (
            self.store.google_connection_change(account_id) is not None
            or not self.local_token_store.status(account_id).get("connected")
        ):
            return {
                key: value
                for key, value in capabilities.items()
                if not key.startswith(("gmail.", "calendar."))
            }
        return capabilities

    def close(self):
        for resource in (self.reasoner, self.sms_adapter, *self.messages.values()):
            close = getattr(resource, "close", None)
            if callable(close):
                close()

    def reasoning_capabilities(self, account_id, revision=None):
        return self.reasoning_context(account_id, revision)["capabilities"]

    def reasoning_context(self, account_id, revision=None, *, event_id=None, text=None, timezone=None):
        from .calendar_plan import NAME, model_capabilities, planning_reference

        connected = self.model_capabilities(account_id)
        context = {"capabilities": model_capabilities(revisions.model_capabilities(revision, connected))}
        if self.stable_model_catalog:
            # Match the managed startup prefix, including when an account disconnects.
            context["catalog_capabilities"] = model_capabilities(
                {key: val for key, val in self.capabilities.items() if read_target(key) is None}
            )
        elif revision:
            context["catalog_capabilities"] = model_capabilities(connected)
        if revision is None and event_id is not None and text is not None and NAME in context["capabilities"]:
            reference = planning_reference(self.store, account_id, event_id, text, timezone)
            if reference is not None:
                context["calendar_reference"] = reference
        return context

    def _external_profile(self, operation):
        spec = read_target(operation)
        if spec is None:
            return None
        return (
            spec.namespace,
            getattr(self, spec.runtime + "_manager"),
            getattr(self, spec.runtime + "_connector"),
            getattr(self, spec.runtime + "_capabilities"),
            spec.provider,
        )

    @property
    def external_capabilities(self):
        return {
            name: contract
            for spec in READ_PROVIDERS
            for name, contract in getattr(self, spec.runtime + "_capabilities").items()
        }

    @property
    def has_external_read_service(self):
        return any(getattr(self, spec.runtime + "_connector") is not None for spec in READ_PROVIDERS)

    @property
    def external_read_managers(self):
        return {
            spec.namespace: manager
            for spec in READ_PROVIDERS
            if spec.namespace != "canvas"
            if (manager := getattr(self, spec.runtime + "_manager")) is not None
        }

    def sync_canvas_connection(self, account_id):
        # Compatibility name retained by existing voice/Studio callers.
        self.sync_external_read_connections(account_id)

    def sync_external_read_connections(self, account_id):
        if self.owner_offline:
            return
        self.store.retire_invalid_read_connections(account_id)
        for spec in READ_PROVIDERS:
            namespace, manager = spec.namespace, getattr(self, spec.runtime + "_manager")
            if manager is None:
                continue
            status = manager.status(account_id)
            if status.get("reason") in {"pending-connect", "pending-revoke"}:
                if self.store.retire_stale_read_stage(
                    namespace, account_id, status.get("revision"), status.get("epoch")
                ):
                    continue
                manager.recover(account_id)
            elif status.get("reason") in {"expired", "owner-epoch-changed"}:
                self.store.retire_external_read_context(
                    namespace,
                    account_id,
                    status.get("revision"),
                    self.store.read_admission_epoch(namespace, account_id),
                )

    def external_selection(self, account, text):
        """Bound external schemas only on explicitly matched provider turns."""
        capabilities = self.external_capabilities
        if (
            not self.owner_offline
            and account.get("sms_provider") != "local"
            and (self.capabilities or capabilities)
        ):
            from .capability_truth import APP_READ, classify_direct
            from .integration_catalog import Selection

            intent = classify_direct(text)
            if intent is not None and intent.kind == APP_READ and intent.app_id is not None:
                spec = next(
                    (entry for entry in READ_PROVIDERS if intent.app_id in {app for app, _ in entry.apps}),
                    None,
                )
                if spec is not None and not getattr(self, spec.runtime + "_capabilities"):
                    return Selection("unavailable", "independent-read-not-configured", intent.app_id)
        if not capabilities or account.get("sms_provider") == "local":
            return None
        from .integration_catalog import AccountAccess, SelectionContext, default_catalog

        owner_id = account["id"]
        bindings = []
        enabled = []
        for spec in READ_PROVIDERS:
            namespace = spec.namespace
            _, manager, _, offered, provider = self._external_profile(namespace)
            if not offered or manager is None:
                continue
            enabled.append(spec)
            status = manager.status(owner_id)
            if status.get("connected") is True and self.store.read_connection_current(
                namespace, owner_id, status.get("revision"), status.get("epoch")
            ):
                bindings.append(
                    AccountAccess(
                        owner_id,
                        provider,
                        owner_id,
                        spec.account_label,
                        spec.account_aliases,
                        frozenset(status.get("scopes", [])),
                        frozenset(offered),
                        True,
                        status["revision"],
                    )
                )
        scope = SelectionContext(owner_id, tuple(bindings), frozenset(capabilities))
        route_text = re.sub(r'"(?:[^"\\]|\\.)*"', " ", text) if self.workspace_capabilities else text
        for spec in enabled:
            if plan := spec.plan():
                route_text = plan.mask_literals(route_text)
        exact_app_id = None
        # This closed full-literal parser cannot accept a mixed provider,
        # missing window or appended instruction. The catalog still checks
        # the selected app, operation, connection, scope and implementation.
        calendar_spec = BY_PROVIDER.get("outlook-calendar")
        if calendar_spec in enabled and any(
            calendar_spec.plan().exact_arguments(text, operation) is not None
            for operation in calendar_spec.operations
        ):
            exact_app_id = "outlook-calendar"
        wrike_spec = BY_PROVIDER.get("wrike")
        if wrike_spec in enabled and any(
            wrike_spec.plan().exact_arguments(text, operation) is not None for operation in wrike_spec.operations
        ):
            exact_app_id = "wrike"
        selection = default_catalog(
            **{
                spec.catalog_enable_key: bool(getattr(self, spec.runtime + "_capabilities"))
                for spec in READ_PROVIDERS
            }
        ).select(route_text, scope, exact_app_id=exact_app_id)
        apps = {app for spec in enabled for app, _ in spec.apps}
        labels = {label for spec in enabled for _, label in spec.apps}
        return selection if selection.app_id in apps or labels.intersection(selection.choices) else None

    def canvas_selection(self, account, text):
        if not self.canvas_capabilities:
            return None
        selected = self.external_selection(account, text)
        return (
            selected
            if selected is not None and (selected.app_id == "canvas" or "Canvas LMS" in selected.choices)
            else None
        )

    def external_binding_current(self, account_id, operation, revision):
        profile = self._external_profile(operation)
        if profile is None or type(revision) is not int:
            return False
        namespace, manager, _, capabilities, _ = profile
        if manager is None or (operation != namespace and operation not in capabilities):
            return False
        try:
            grant = manager.load(account_id)
            admission = getattr(grant, "epoch" if namespace == "canvas" else "account_epoch", None)
            return (
                grant is not None
                and getattr(grant, "account_id", None) == account_id
                and getattr(grant, "revision", None) == revision
                and (namespace == "canvas" or getattr(grant, "namespace", None) == namespace)
                and self.store.read_connection_current(namespace, account_id, revision, admission)
            )
        except (ProviderError, AttributeError, ValueError, TypeError, OSError):
            return False

    def canvas_binding_current(self, account_id, revision):
        return self.external_binding_current(account_id, "canvas", revision)

    @staticmethod
    def external_proposal_kwargs(selection):
        if selection.operation.provider == "canvas":
            return {"canvas_revision": selection.connection_revision}
        return {
            "external_read": {
                "namespace": BY_PROVIDER[selection.operation.provider].namespace,
                "revision": selection.connection_revision,
            }
        }

    def external_selection_reply(self, selection):
        if selection.app_id == "canvas" or "Canvas LMS" in selection.choices:
            return self.canvas_selection_reply(selection)
        if selection.reason == "multiple-apps":
            return "Which app should I check first: " + ", ".join(selection.choices) + "?"
        for spec in READ_PROVIDERS:
            if selection.app_id in {app for app, _ in spec.apps} and (plan := spec.plan()):
                if selection.status == "clarify":
                    return plan.CLARIFY
                return f"That {spec.label} read isn't available for this connected account. Review the separate read authorization and permissions."
        if selection.status == "clarify":
            return "Should I find Drive file names, check one exact file's metadata, or read an exact Google Docs document?"
        return "That Google Workspace read isn't available for this connected account. Review the separate Workspace connection and permissions."

    @staticmethod
    def workspace_search_prefixes(text):
        matches = re.findall(
            r'\b(?:name\s+prefix|prefix|named|for)\s*[:=]?\s*("(?:[^"\\]|\\.)*")', text, re.IGNORECASE
        )
        try:
            values = tuple(dict.fromkeys(json.loads(item) for item in matches))
            from .google_workspace_provider import _literal_prefix

            for value in values:
                _literal_prefix(value)
        except (ValueError, TypeError, ProviderError):
            return ()
        return (
            values
            if all(type(value) is str and 1 <= len(value) <= 128 and value.strip() for value in values)
            else ()
        )

    @staticmethod
    def workspace_ids(text, operation):
        label = r"file\s+id" if operation == "drive.metadata.get" else r"(?:doc|document)\s+id"
        prefix = r"\b" + label + r"\s*[:#]?\s*"
        if re.search(
            prefix + r"[A-Za-z0-9_-]+\s*(?:,|and\b|or\b|/)\s*[A-Za-z0-9_-]+", text, re.IGNORECASE | re.ASCII
        ):
            return ()
        pattern = prefix + r"([A-Za-z0-9_-]{1,256})(?=$|[\s,;]|[.!?](?:\s|$))"
        return tuple(dict.fromkeys(re.findall(pattern, text, re.IGNORECASE | re.ASCII)))

    @staticmethod
    def workspace_limits(text):
        text = re.sub(r'"(?:[^"\\]|\\.)*"', " ", text)
        values = tuple(
            dict.fromkeys(
                int(value)
                for value in re.findall(
                    r"\b(?:max(?:imum)?|limit|at most)\s*[:=]?\s*([0-9]+)\b",
                    text,
                    re.IGNORECASE | re.ASCII,
                )
            )
        )
        return values or (10,)

    def external_input_question(self, selection, text):
        name = selection.operation.name
        spec = BY_PROVIDER[selection.operation.provider]
        if plan := spec.plan():
            args = plan.exact_arguments(text, name)
            if args is None:
                return self.external_details_reply(selection)
            try:
                grant = getattr(self, spec.runtime + "_manager").load(selection.account_ref)
            except ProviderError:
                grant = None
            if (
                grant is None
                or grant.revision != selection.connection_revision
                or not plan.matches_admitted(grant, args)
            ):
                return plan.NOT_ADMITTED
        if name == "canvas.assignments.list" and len(self.canvas_course_ids(text)) != 1:
            return "Which Canvas course ID should I use? I can list your courses first."
        if name == "drive.search" and (
            len(self.workspace_search_prefixes(text)) != 1
            or len(self.workspace_limits(text)) != 1
            or not 1 <= self.workspace_limits(text)[0] <= 30
        ):
            return 'What literal file name prefix should I search in Drive? Put the prefix in quotes (for example, "Project"). The limit is 1 to 30.'
        if name in {"drive.metadata.get", "docs.read"} and len(self.workspace_ids(text, name)) != 1:
            return (
                "Please confirm the exact Drive file ID."
                if name == "drive.metadata.get"
                else "Please confirm the exact Google Docs document ID."
            )
        return None

    def exact_owner_read_action(self, selection, account_id, text):
        """Compile only a selected closed read from the current owner's literal.

        No model, receipt or execution is implied. The ordinary selected
        action checker and transactional review/dispatch fences still apply.
        The two authenticated channel callers supply the actual current turn.
        """
        operation = selection.operation
        if (
            selection.status != "selected"
            or operation is None
            or operation.name not in EXACT_OWNER_READ_OPERATIONS
        ):
            return None
        spec = BY_PROVIDER.get(operation.provider)
        if (
            spec is None
            or operation.name not in spec.operations
            or not selection.matches_operation(operation.name, account_id, selection.connection_revision)
        ):
            raise ProviderError("external-read-proposal-unverified")
        plan = spec.plan()
        if plan is None:
            raise ProviderError(spec.error_prefix + "-proposal-unverified")
        args = plan.exact_arguments(text, operation.name)
        if args is None:
            return None
        return {"name": operation.name, "arguments": args}

    def exact_owner_read_binding_current(self, selection, account_id):
        """Recheck the exact configured read and protected/local grant proof.

        Unlike an inferred model capability, this path cannot use a changed
        operation, schema, scope, grant revision, admission epoch or owner.
        Only local grant reads occur here, including during Store.propose.
        """
        operation = selection.operation
        if (
            self.owner_offline
            or selection.status != "selected"
            or operation is None
            or operation.name not in EXACT_OWNER_READ_OPERATIONS
            or operation.permission != "read"
            or operation.implementation != "pilot"
            or not selection.matches_operation(operation.name, account_id, selection.connection_revision)
        ):
            return False
        spec = BY_PROVIDER.get(operation.provider)
        if spec is None or operation.name not in spec.operations or operation.app_id not in dict(spec.apps):
            return False
        try:
            namespace, manager, connector, offered, _ = self._external_profile(operation.name)
            contract = offered.get(operation.name)
            if (
                namespace != spec.namespace
                or manager is None
                or not callable(connector)
                or type(contract) is not dict
                or contract.get("mutation") is not False
                or contract.get("parameters") != operation.capability()["parameters"]
                or frozenset(contract.get("scopes", ())) != operation.scopes
            ):
                return False
            grant = manager.load(account_id)
            return (
                grant is not None
                and grant.account_id == account_id
                and grant.namespace == namespace
                and grant.revision == selection.connection_revision
                and operation.scopes <= grant.scopes
                and self.store.read_connection_current(
                    namespace, account_id, grant.revision, grant.account_epoch
                )
            )
        except (ProviderError, AttributeError, ValueError, TypeError, OSError):
            return False

    def exact_owner_read_source_current(self, account_id, event_id, text):
        """Bind a compiled literal to the actual persisted authenticated turn."""
        if type(event_id) is not str or type(text) is not str or not event_id:
            return False
        try:
            with self.store.read_db() as db:
                row = db.execute(
                    "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                    (account_id, event_id),
                ).fetchone()
            return bool(row is not None and type(row[0]) is str and row[0].strip() == text.strip())
        except (sqlite3.Error, OSError, ValueError, TypeError):
            return False

    @staticmethod
    def external_details_reply(selection):
        provider = selection.operation.provider
        if provider == "canvas":
            return "Please confirm the exact Canvas course ID before I check assignments."
        if plan := BY_PROVIDER[provider].plan():
            return plan.details_reply(selection.operation.name)
        return "Please confirm the exact file, document ID or quoted search prefix before I check Workspace."

    def check_external_action(self, selection, account_id, text, action):
        if selection.operation.provider == "canvas":
            return self.check_canvas_action(selection, account_id, text, action)
        spec = BY_PROVIDER[selection.operation.provider]
        invalid = spec.error_prefix + "-proposal-unverified"
        if not isinstance(action, dict) or set(action) != {"name", "arguments"}:
            raise ProviderError(invalid)
        name, args = action["name"], action["arguments"]
        if not selection.matches_operation(name, account_id, selection.connection_revision):
            raise ProviderError(invalid)
        if plan := spec.plan():
            validate_arguments(getattr(self, spec.runtime + "_capabilities")[name]["parameters"], args)
            owner_args = plan.exact_arguments(text, name)
            canonical = plan.canonical_arguments(name, args)
            grant = getattr(self, spec.runtime + "_manager").load(account_id)
            if (
                owner_args != canonical
                or grant is None
                or grant.revision != selection.connection_revision
                or not plan.matches_admitted(grant, canonical)
            ):
                raise ProviderError(spec.error_prefix + "-owner-details-unconfirmed")
            return name, canonical
        validate_arguments(self.workspace_capabilities[name]["parameters"], args)
        if name == "drive.search":
            prefixes, limits = self.workspace_search_prefixes(text), self.workspace_limits(text)
            if (
                len(prefixes) != 1
                or len(limits) != 1
                or args["name_prefix"] != prefixes[0]
                or args.get("max_results", 10) != limits[0]
            ):
                raise ProviderError("workspace-owner-details-unconfirmed")
        else:
            ids = self.workspace_ids(text, name)
            field = "file_id" if name == "drive.metadata.get" else "document_id"
            if len(ids) != 1 or args[field] != ids[0]:
                raise ProviderError("workspace-owner-details-unconfirmed")
        return name, args

    @staticmethod
    def canvas_selection_reply(selection):
        if selection.reason == "multiple-apps":
            return "Which app should I check first: Canvas or the other app you mentioned?"
        if selection.status == "clarify":
            return "Would you like me to list your Canvas courses or the assignments for one course?"
        return "That Canvas read isn't available for the connected account. Review the connection and permissions in settings."

    @staticmethod
    def canvas_course_ids(text):
        from .policy import unquoted_instructions

        text = unquoted_instructions(text)
        prefix = r"\bcourse\s+(?:id\s*)?[:#]?\s*"
        flags = re.IGNORECASE | re.ASCII
        if re.search(prefix + r"[0-9]+\s*(?:,|and\b|or\b|/)\s*[0-9]+", text, flags):
            return ()
        ids = tuple(dict.fromkeys(re.findall(prefix + r"([1-9][0-9]{0,18})\b(?![./-][0-9])", text, flags)))
        return ids if all(int(value) <= 2**63 - 1 for value in ids) else ()

    def check_canvas_action(self, selection, account_id, text, action):
        """Recheck exact selected operation; never derive a course ID from model guesses."""
        if not isinstance(action, dict) or set(action) != {"name", "arguments"}:
            raise ProviderError("canvas-proposal-unverified")
        name, args = action["name"], action["arguments"]
        if not selection.matches_operation(name, account_id, selection.connection_revision):
            raise ProviderError("canvas-proposal-unverified")
        validate_arguments(self.canvas_capabilities[name]["parameters"], args)
        if name == "canvas.assignments.list":
            ids = self.canvas_course_ids(text)
            if len(ids) != 1 or args["course_id"] != ids[0]:
                raise ProviderError("canvas-course-id-unconfirmed")
        return name, args

    @contextmanager
    def connected(self, account_id):
        if self.connector is None:
            raise ProviderError("connection-not-configured")
        connector = self.connector(account_id)
        try:
            yield connector
        finally:
            if callable(getattr(connector, "close", None)):
                connector.close()

    def ingest(self, account_id, request):
        event = self.sms_adapter(account_id).verify_inbound(request)
        if event is None:
            return "refused"
        self.sync_canvas_connection(account_id)
        return self.store.receive(account_id, event["receipt"], event["body"])

    def ingest_messages(self, account_id, ingress, *, expected_channel=None):
        channel = self.messages.get(account_id)
        if channel is None or (expected_channel is not None and channel is not expected_channel):
            return "refused"
        return channel.receive(self.store, account_id, ingress)

    def messages_delivery(self, account_id, ingress, *, expected_channel=None):
        channel = self.messages.get(account_id)
        if channel is None or (expected_channel is not None and channel is not expected_channel):
            return "refused"
        return channel.delivery(self.store, account_id, ingress)

    def voice_text_route(self, account):
        """Select the configured owner's text thread, preserving a native preference on failure."""
        channel = self.messages.get(account["id"])
        if channel is None:
            return "SMS", None
        if channel.owner is not None and channel.owner != account["owner"]:
            return None
        binding = channel.binding()
        return (channel.transport, binding) if binding is not None else None

    def messages_binding_current(self, account_id, binding):
        channel = self.messages.get(account_id)
        return binding is None or (channel is not None and channel.current(binding))

    def voice_handoff_state(self, account_id, event_id, *, timeout=None):
        return self.store.voice_handoff_state(
            account_id,
            event_id,
            messages_current=lambda binding: self.messages_binding_current(account_id, binding),
            timeout=timeout,
        )

    def queue_voice_handoff(self, account, event_id, current):
        if self.owner_offline:
            return "unavailable"
        if not current():
            return None
        account_id = account["id"]
        saved = self.voice_handoff_state(account_id, event_id)
        if saved is not None:
            return saved if current() else None
        route = self.voice_text_route(account)
        binding = route[1] if route is not None else None
        allow_new = route is not None
        if allow_new and binding is None:
            available = getattr(self.sms_adapter, "handoff_available", None)
            allow_new = callable(available) and available(account)
        return self.store.queue_voice_handoff(
            account_id,
            event_id,
            current,
            binding=binding,
            messages_current=lambda saved_binding: self.messages_binding_current(account_id, saved_binding),
            allow_new=allow_new,
        )

    def delivery(self, account_id, request):
        event = self.sms_adapter(account_id).verify_delivery(request)
        if event is None:
            return "refused"
        if event["status"] == "ignored":
            return "ignored"
        outcome = self.store.delivery(account_id, event["operation"], event["receipt"], event["status"])
        if outcome == "reconciled":
            from .privacy import blocked

            with self.store.db() as db:
                if blocked(db, account_id, event["operation"]):
                    return outcome  # Awaited status must not start another audit/reply after erasure.
            self.store.enqueue(
                account_id,
                "sms_audit",
                {"receipt": event["receipt"]},
                event["operation"],
                parent=event["operation"],
            )
        return outcome

    def ingest_bandwidth_events(self, account_id, events):
        """Only accept batches already authenticated and bound by the adapter."""
        if self.store.account(account_id).get("sms_provider") != "bandwidth":
            raise ProviderError("sms-provider-mismatch")
        outcomes = []
        for event in events:
            if event["kind"] == "inbound":
                outcomes.append(
                    self.store.receive(
                        account_id,
                        event["receipt"],
                        event["body"],
                        bandwidth_created_at=event.get("created_at"),
                    )
                )
            elif event["kind"] == "handoff":
                outcomes.append(
                    self.store.record_bandwidth_handoff(
                        account_id, event["operation"], event["receipt"], event.get("occurred_at")
                    )
                )
            elif event["state"] in {"delivered", "failed", "uncertain"}:
                outcomes.append(
                    self.store.delivery(
                        account_id,
                        event["operation"],
                        event["receipt"],
                        "undelivered" if event["state"] == "failed" else event["state"],
                        bandwidth=True,
                        bandwidth_error_code=event.get("error_code"),
                    )
                )
            else:
                outcomes.append("ignored")
        return outcomes

    def _reply(self, task, text, *, presentation=None, reply_expires=None):
        result = {"reply": text}
        if presentation is not None:
            result["presentation"] = presentation
        self.store.finish(task, "verified", result=result, reply=text, reply_expires=reply_expires)

    def _conversation(self, task):
        self.sync_google_disconnect(task["account_id"])
        self.sync_canvas_connection(task["account_id"])
        if not self.store.current(task):
            return
        with self.store.read_db() as db:
            privacy.require_canvas_reply_current(db, self.canvas_manager, task["account_id"])
            privacy.require_external_read_reply_current(db, self.external_read_managers, task["account_id"])
        account_id, text = task["account_id"], task["args"]["text"].strip()
        from .studio_calendar_entry import recognizes as calendar_form

        if calendar_form(text):
            return self._reply(
                task,
                "New Calendar event requires your normal connected Studio session. No event was created.",
            )
        messages_binding = task["args"].get("messages_binding")
        messages = self.messages.get(account_id)
        recipient = None

        def messages_current():
            return self.messages_binding_current(account_id, messages_binding) and (
                recipient is None or self.messages_binding_current(account_id, recipient.question_binding)
            )

        if not messages_current():
            raise ProviderError("text-authority-changed")
        from .studio_calendar_cancel import recognizes as selected_cancel, recognizes_recheck as cancel_check

        if selected_cancel(text) or cancel_check(text):
            return self._reply(task,"Use the exact selected event in normal connected Studio. Nothing was removed or retried.")
        from .studio_lead_send import recognizes as lead_send_request
        if lead_send_request(text):
            return self._reply(task,"Open the exact lead in normal Studio. Nothing was sent.")
        from .studio_briefing_now import recognizes as briefing_now_request
        if briefing_now_request(text):
            return self._reply(task,"Open normal Studio to review a fresh local briefing. Nothing was fetched or sent.")
        from .studio_mail_drafts import recognizes as draft_review_request
        if draft_review_request(text):
            return self._reply(task,"Open the saved local email draft in normal Studio. Nothing was sent.")
        from .studio_reminder_replace import recognizes as reminder_replacement_request
        if reminder_replacement_request(text):
            return self._reply(task,"Choose the exact current scheduled reminder in normal Studio. Nothing was replaced.")
        from .studio_task_reminder import recognizes as task_reminder_request
        if task_reminder_request(text):
            return self._reply(task,"Choose the current exact Google task in normal connected Studio. No reminder was scheduled.")
        from .studio_task_calendar import recognizes as task_calendar_request
        if task_calendar_request(text):
            return self._reply(task,"Choose the current exact Google task in connected Studio. No event was created.")
        from .studio_calendar_task import recognizes as calendar_task_request
        if calendar_task_request(text):
            return self._reply(task,"Choose the current exact Calendar event and admitted Google Tasks list in connected Studio. No task was created.")
        from .gmail_calendar_event import recognizes as gmail_calendar_request

        if gmail_calendar_request(text):
            return self._reply(task, "Use the current displayed Gmail message in normal connected Studio. No event was created.")
        from .gmail_followup_reminder import recognizes as gmail_reminder_request

        if gmail_reminder_request(text):
            return self._reply(task, "Open the exact verified Gmail message in normal connected Studio. No reminder was scheduled.")
        from .studio_calendar_reminder import recognizes as selected_reminder

        if selected_reminder(text):
            return self._reply(task, "Open the verified event in normal connected Studio to prepare a reminder. Nothing was scheduled.")
        from .studio_calendar_reschedule import recognizes as selected_reschedule

        if selected_reschedule(text):
            return self._reply(
                task,
                "Open a current verified Calendar event in normal Studio to prepare an exact reschedule. Nothing was changed.",
            )
        from .studio_combined_day_plan import recognizes as day_plan_request

        if day_plan_request(text):
            return self._reply(
                task,
                "The combined day plan requires your current normal Studio session so the exact Calendar read can be reviewed. No work was changed.",
            )
        from .studio_gmail_reply import recognizes as reply_form

        if reply_form(text):
            return self._reply(
                task,
                "Open the verified Gmail message in connected Studio to review a reply. Nothing was sent.",
            )
        from .studio_calendar_offer import recognizes as offer_form
        from .calendar_offer_conversation import (
            recognizes as natural_offer,
            requires_clarification as natural_offer_clarification,
        )

        if offer_form(text):
            return self._reply(
                task,
                "Open the verified Calendar check in connected Studio to review an availability email. Nothing was sent.",
            )
        if (
            natural_offer(text)
            or natural_offer_clarification(text)
            or task["args"].get("calendar_offer_text_turn") is True
        ):
            from .calendar_offer_text_continuity import respond as text_offer
            from .studio_calendar_offer import grant_ready

            if task["args"].get("calendar_offer_text_turn") is not True:
                return self._reply(
                    task, "Please repeat the offer after a complete saved Calendar reply. Nothing was sent."
                )
            account = self.store.account(account_id)
            offer = text_offer(self.store, account, task)
            if offer is None:
                return self._reply(
                    task, "I couldn't match that offer to a delivered Calendar reply. Nothing was sent."
                )
            if offer["args"] is None:
                return self._reply(task, offer["reply"], presentation=offer["presentation"])
            if not grant_ready(self, account_id):
                return self._reply(
                    task, "Calendar and Gmail need current permission for that offer. Nothing was sent."
                )
            if self.store.propose(
                task,
                "gmail.send",
                offer["args"],
                False,
                require_review=True,
                source_current=lambda: messages_current() and grant_ready(self, account_id),
                calendar_offer=offer["metadata"],
            ):
                return
            return self._reply(task, "That exact Calendar offer is no longer current. Nothing was sent.")
        text = revisions.control_text(text)
        account = self.store.account(account_id)
        from .microsoft_todo_create_plan import PREFIX as todo_create_prefix

        if text.startswith(todo_create_prefix):
            return self._reply(
                task,
                "Creating a Microsoft To Do task requires your normal connected Studio review. Nothing was created.",
            )
        ignored_contact_update = task["args"].get("preference_update_ignored")
        if ignored_contact_update == "expired":
            return self._reply(task, "Your text arrived after that pause would have ended.")
        if ignored_contact_update == "superseded":
            return self._reply(task, "That contact request arrived after a more recent change.")
        preference_error = "I couldn't update the contact settings. Review them in local account settings."
        if task["args"].get("preference_update_refused"):
            return self._reply(task, preference_error)
        update = task["args"].get("preference_update")
        if update is None:
            # Earlier conversation records may predate the intake patch.
            update = parse_contact_request(text, task["created"], account["timezone"])
            if update is not None:
                try:
                    self.store.set_preferences(
                        account_id,
                        update,
                        source=task["args"]["event_id"],
                        expected_epoch=account["epoch"],
                        merge_contact=True,
                    )
                except (ValueError, TypeError, OverflowError, OSError):
                    return self._reply(task, preference_error)
        if update is not None:
            # Record confirmation locally even when the new preference suppresses the reply.
            if "temporary_restriction" in update:
                timezone_name = task["args"].get("preference_timezone", account["timezone"])
                restriction = update["temporary_restriction"]
                return self._reply(
                    task,
                    temporary_contact_confirmation(update, timezone_name),
                    reply_expires=restriction["until"] if restriction else None,
                )
            return self._reply(task, "Contact preferences updated: " + encode(update))
        from .work_status import (
            home_recheck_id,
            is_recheck_followup,
            recheck,
            recheck_task_id,
            respond as work_status,
        )

        if draft_id := home_recheck_id(text):
            return recheck(self, task, account, None, messages_current, home_draft=draft_id)
        if text.upper() == "HOME RECHECK":
            return self._reply(
                task, "Text HOME RECHECK followed by the draft ID from your private Company session."
            )

        target = recheck_task_id(text)
        if target is not None or is_recheck_followup(text):
            return recheck(self, task, account, target, messages_current)
        if text.upper() == "RECHECK":
            return self._reply(task, "Text RECHECK followed by the task ID to check Google for the outcome.")
        from .presence import respond as company_respond

        presentation_evidence: dict[str, object] = {}
        company = company_respond(
            self,
            account,
            text,
            task["args"]["event_id"],
            lambda: self.store.current(task) and messages_current(),
            channel="sms",
            timings=presentation_evidence,
            messages_binding=messages_binding,
        )
        if company is not None:
            reply, action_id = company
            result = {"reply": reply, "action": action_id}
            if presentation_evidence:
                result["presentation"] = presentation_evidence
            self.store.finish(task, "verified", result=result, reply=reply)
            return
        from .signup_sms import respond as signup_respond

        if signup_respond(self.store, task):
            return
        status = work_status(
            self.store,
            account,
            text,
            task["args"]["event_id"],
            channel="sms",
            followup=task["args"].get("status_followup"),
            bound_target=task["args"].get("status_target"),
        )
        if status is not None:
            reply, evidence = status
            return self._reply(task, reply, presentation={"work_status": evidence})
        presentation = parse_preference_command(text, account["preferences"], channel="sms")
        if presentation is not None:
            if presentation["kind"] == "update":
                presentation = self.store.set_preferences(
                    account_id,
                    command=text,
                    source=task["args"]["event_id"],
                    expected_epoch=account["epoch"],
                )
            return self._reply(task, presentation["reply"])
        control = revisions.control_name(text)
        if is_ending(text) or control in {"thanks", "thank you"}:
            return self._reply(task, render_event("ending", preferences=account["preferences"]))
        if control in {"hold on", "give me a second", "just listen"}:
            return self._reply(task, render_event("pause", preferences=account["preferences"]))
        if control == "wait":
            return self._reply(task, render_event("wait_for_change", preferences=account["preferences"]))
        if control in revisions.DROP_CONTROLS:
            return self._reply(
                task,
                "I'll leave that topic here. To cancel pending work, use CANCEL followed by its task ID.",
            )
        match = EXACT_REVIEW_COMMAND.fullmatch(text)
        if match:
            command, target = match[1].lower(), match[2]
            if command == "approve":
                decision = self.store.approve_with_result(
                    account_id,
                    target,
                    source_current=messages_current,
                    source_event_id=task["args"]["event_id"],
                    source_messages_binding=messages_binding,
                    source_transport=messages.transport
                    if messages_binding is not None and messages
                    else None,
                )
                if decision == "unavailable":
                    return self._reply(task, "That approval is unavailable or expired.")
                presentation = (
                    {"approval_for": target} if decision == "approved" else {"approval_refusal": decision}
                )
                reply = render_event(decision, preferences=account["preferences"])
                if decision == REVIEW_CONTACT_STALE:
                    reply += f"\nREVISE {target}: change the recipient to <address>"
                return self._reply(
                    task,
                    reply,
                    presentation=presentation,
                )
            changed = task["args"].get("cancel_result")
            if changed is None:
                changed = self.store.cancel(account_id, target)
            return self._reply(
                task,
                "Cancelled pending work."
                if changed
                else "Your cancellation is recorded. The provider outcome is unconfirmed; no further writes are authorized for that task."
                if self.store.cancellation_requested(account_id, target)
                else "It is no longer cancellable; an in-flight action may already have reached the provider.",
            )
        remember = re.fullmatch(r"(?is)remember\s+([^:]{1,80}):\s*(.{1,2000})", text)
        if remember:
            with self.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                if not self.store.current(task, _db=db):
                    return
                self.store.remember(
                    account_id,
                    remember[1].strip(),
                    remember[2].strip(),
                    task["args"]["event_id"],
                    _db=db,
                    owner_explicit=True,
                )
            return self._reply(
                task,
                "Remembered. You can correct it with Remember using the same name, or remove it with Forget name.",
            )
        if text.lower().startswith("forget "):
            with self.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                if not self.store.current(task, _db=db):
                    return
                self.store.forget(account_id, text[7:].strip(), _db=db)
            return self._reply(
                task,
                "Removed that memory and cleared the conversation context. Retained audit records and backups follow their retention policy.",
            )
        revision = revisions.for_turn(self.store, account_id, task["args"]["event_id"])
        if revision is None and (selection := self.external_selection(account, text)) is not None:
            return self._external_conversation(task, account, text, selection, messages_current)
        mail_repair = revisions.preproposal_mail_action(
            self, account_id, task["args"]["event_id"], revision, text
        )
        if mail_repair is not None:
            return self.store.propose(
                task, "gmail.send", mail_repair, False, source_current=messages_current, mail_repair=True
            )
        if revision and revision["state"] == "before-proposal":
            from .calendar_plan import clarification, preproposal_date_for_turn

            try:
                date_repair = preproposal_date_for_turn(self, account, task["args"]["event_id"], revision)
            except ProviderError as error:
                if not messages_current():
                    raise ProviderError("text-authority-changed") from None
                return self._reply(task, clarification(error))
            if date_repair is not None:
                action, metadata = date_repair
                return self.store.propose(
                    task,
                    action["name"],
                    action["arguments"],
                    False,
                    source_current=messages_current,
                    calendar_plan=metadata,
                )
        if revisions.finish_calendar_refresh_turn(self.store, task, revision, account["preferences"]):
            return
        preflight = revisions.reply_before_model(revision, preferences=account["preferences"])
        if preflight is not None:
            return self._reply(task, preflight)
        clarify = revisions.clarification_before_model(revision, text)
        if clarify:
            revisions.awaiting_details(self.store, revision)
            return self._reply(task, revisions.clarification_reply(revision, clarify, trusted=True))
        if revision is None:
            from .quick_replies import answer, record_timing

            quick = answer(
                text,
                account["preferences"],
                channel="sms",
                now=self.store.clock(),
                timezone_name=account["timezone"],
            )
            if quick is not None:
                record_timing(presentation_evidence, quick)
                return self.store.finish(
                    task,
                    "verified",
                    result={"reply": quick.text, "presentation": presentation_evidence},
                    reply=quick.text,
                )
        try:
            fast_plan = revisions.recipient_only_plan(revision, text) or revisions.date_only_plan(
                revision, text
            )
        except ProviderError as error:
            revisions.awaiting_details(self.store, revision)
            return self._reply(
                task,
                revisions.clarification_reply(revision, revisions.date_clarification(error), trusted=True),
            )
        if fast_plan:
            action = fast_plan["action"]
            if len(action["name"] + encode(action["arguments"])) > 1000:
                revisions.awaiting_details(self.store, revision)
                return self._reply(
                    task,
                    revisions.clarification_reply(
                        revision,
                        "Please shorten the corrected draft so it fits an exact SMS review."
                        if action["name"] == "gmail.send"
                        else "Please shorten the title or description so the corrected payload fits an exact SMS review.",
                        trusted=True,
                    ),
                )
            validate_arguments(self.capabilities[action["name"]]["parameters"], action["arguments"])
            return self.store.propose(
                task,
                action["name"],
                action["arguments"],
                False,
                revision_id=revision["id"],
                source_current=messages_current,
            )
        from .calendar_plan import (
            ClockAnswerBeforeDelivery,
            acknowledge_unlinked_create,
            arrival_date_question,
            clarification,
            digest,
            direct_availability_action,
            for_turn,
            open_clock_question,
            question_answer_action,
            record_calendar_question,
        )

        event_id = task["args"]["event_id"]
        if not revision and (
            question := arrival_date_question(self, account, event_id, text)
            or open_clock_question(self, account, event_id, text)
        ):
            if not messages_current():
                raise ProviderError("text-authority-changed")
            return self._reply(task, question)

        try:
            action = question_answer_action(self, account, event_id, text) if not revision else None
            bound_question_answer = action is not None
            if action is None and not revision:
                action = direct_availability_action(self, account, event_id, text)
        except ProviderError as error:
            if not messages_current():
                raise ProviderError("text-authority-changed") from None
            if isinstance(error, ClockAnswerBeforeDelivery) and self.store.clock() < error.expires:
                return self._reply(
                    task,
                    clarification(error),
                    presentation={"calendar_clock_retry": error.proof},
                    reply_expires=error.expires,
                )
            if isinstance(error, ClockAnswerBeforeDelivery):
                error = ProviderError("calendar-plan-needs-fresh-review")
            return self._reply(task, clarification(error))
        mail_contact = None
        context_reduced = False
        if "mail_recipient_answer" in task["args"]:
            if "gmail.send" not in self.model_capabilities(account_id):
                return self._reply(task, contacts.ANSWER_REPLY)
            if retry := task["args"].get("mail_recipient_retry"):
                return self._reply(
                    task,
                    contacts.HANDOFF_WAIT_REPLY,
                    presentation={"mail_recipient_retry": retry},
                    reply_expires=retry["expires"],
                )
            try:
                with self.store.db() as db:
                    recipient = contacts.read_answer(db, account, task["args"], self.store.clock())
            except ProviderError:
                return self._reply(task, contacts.ANSWER_REPLY)
            if not messages_current():
                return self._reply(task, contacts.ANSWER_REPLY)
            if isinstance(recipient, contacts.RecipientReadback):
                return self._reply(
                    task, recipient.question(account["preferences"]), presentation=recipient.presentation()
                )
            action = recipient.exact_action()
        if action is None:
            try:
                mail_contact = contacts.for_turn(
                    self.store,
                    account_id,
                    text,
                    allow_short=revision is None and "gmail.send" in self.model_capabilities(account_id),
                )
            except contacts.RecipientAmbiguity as ambiguity:
                if not messages_current():
                    raise ProviderError("text-authority-changed") from None
                return self._reply(
                    task, ambiguity.question(account["preferences"]), presentation=ambiguity.presentation()
                )
            action = contacts.exact_short_draft(mail_contact, text)
        if action is None:
            from .model_readiness import available

            model_ready = available(self.reasoner)
            if task["error"] == "reasoning-deadline-exceeded" and self.model_slot_idle is not None:
                from .model_readiness import RETRY_SLOT_WAIT_SECONDS

                if not self.store.reasoning_retry_current(task, RETRY_SLOT_WAIT_SECONDS):
                    raise ProviderError("reasoning-deadline-exceeded")
                if not model_ready or not self.model_slot_idle():
                    return self.store.defer_reasoning(task, notify=False)
            if not model_ready:
                return self.store.defer_reasoning(task)
            if not self.store.reserve_reasoning(account_id, task["id"], self.daily_model_calls):
                raise ProviderError("reasoning-usage-limit")
            started = time.monotonic()
            lane_scope = {}
            history = self.store.history(
                account_id,
                event_id=task["args"]["event_id"],
                for_reasoning=True,
                lane_scope=lane_scope,
                allow_lane_recall=revision is None and recipient is None and mail_contact is None,
            )
            if not history or history[-1]["role"] != "user" or history[-1]["content"] != text:
                history.append({"role": "user", "content": text, "created": task["created"]})
            memories = self.store.memories(account_id)
            if mail_contact is not None:
                memories.append(contacts.context(mail_contact))
            if revision:
                memories.append(revisions.context_memory(revision))
            context = self.reasoning_context(
                account_id,
                revision,
                event_id=task["args"]["event_id"],
                text=text,
                timezone=account["timezone"],
            )
            if recipient is not None:
                try:
                    recipient.scope_reasoning(history, context)
                except ProviderError:
                    return self._reply(task, contacts.ANSWER_REPLY)
            plan, usage = self.reasoner.respond(
                history=history,
                memories=memories,
                **context,
                now=utc(self.store.clock()),
                timezone=account["timezone"],
                wording_profile=effective_profile(account["preferences"], "sms"),
                channel="sms",
            )
            self.store.record_usage(
                task,
                "reasoning-tokens",
                units=usage.get("total_tokens"),
                unit="token",
                latency_ms=(time.monotonic() - started) * 1000,
                outcome="completed",
            )
            action = plan.get("action")
            context_reduced = plan.get("host_context_reduced") is True
            if action is not None and lane_scope.get("cross_focus"):
                if not self.store.current(task) or not messages_current():
                    raise ProviderError("text-authority-changed")
                return self._reply(
                    task, render_event("lane_work_details", preferences=account["preferences"], channel="sms")
                )
        if not self.store.current(task):
            return
        if not messages_current():
            raise ProviderError("text-authority-changed")
        if recipient is not None and action is not None:
            try:
                action = recipient.check_action(action)
            except ProviderError:
                return self._reply(task, contacts.ANSWER_REPLY)
        try:
            action = contacts.bind_short_draft(mail_contact, action)
        except ProviderError:
            return self._reply(task, contacts.CONFIRMATION_REPLY)
        if action is None:
            from .reply_guard import present

            guarded = present(plan["reply"], account["preferences"], channel="sms", user_text=text)
            reply = guarded.text
            if revision:
                revisions.awaiting_details(self.store, revision)
                reply = revisions.clarification_reply(revision, reply)
            return self._reply(task, reply, presentation={"model_guard": guarded.evidence})
        try:
            action, calendar_context = for_turn(
                self.store,
                account,
                task["args"]["event_id"],
                action,
                revisions.model_capabilities(revision, self.model_capabilities(account_id)),
                revision=bool(revision),
                bound_question_answer=bound_question_answer,
            )
        except ProviderError as error:
            if revision:
                revisions.awaiting_details(self.store, revision)
                return self._reply(
                    task, revisions.clarification_reply(revision, clarification(error), trusted=True)
                )
            if error.code == "calendar-create-request-unverified":
                response = acknowledge_unlinked_create(
                    self,
                    account,
                    task,
                    text,
                    channel="sms",
                    current=lambda: self.store.current(task) and messages_current(),
                )
                if not self.store.current(task):
                    return
                if not messages_current():
                    raise ProviderError("text-authority-changed") from None
                if response is not None:
                    return self._reply(task, response.text, presentation={"model_guard": response.evidence})
            question = record_calendar_question(self.store, account, task["args"]["event_id"], action, error)
            return self._reply(task, question or clarification(error, preferences=account["preferences"]))
        name, args = action["name"], action["arguments"]
        if read_target(name) is not None:
            raise ProviderError("external-read-scope-not-selected")
        if name not in self.capabilities:
            raise ProviderError("unknown-capability")
        if name == LATEST_BRIEFING_TOOL:
            from .work_status import resolve_briefing

            reply, evidence = resolve_briefing(self.store, account, args, task["args"]["event_id"])
            return self._reply(task, reply, presentation={"work_status": evidence})
        if name == "task.status":
            from .work_status import resolve

            reply, evidence = resolve(
                self.store,
                account,
                args,
                task["args"]["event_id"],
                channel="sms",
                context_reduced=context_reduced,
            )
            return self._reply(task, reply, presentation={"work_status": evidence})
        if not revision:
            if name == "gmail.send":
                args = {**args, **owner_mail_literals(text)}
            validate_arguments(self.capabilities[name]["parameters"], args)
        if revision:
            try:
                args = revisions.canonical_replacement(revision, name, args, text)
                validate_arguments(self.capabilities[name]["parameters"], args)
            except ProviderError as error:
                revisions.awaiting_details(self.store, revision)
                return self._reply(task, revisions.replacement_clarification(revision, error))
        allowed = self.store.permitted(account_id, name, args)
        proposal = name + " " + encode(args)
        if len(proposal) > 1000:
            return self._reply(
                task,
                "The proposed action is too long to review in one SMS. Please shorten it or use the local activity view.",
            )
        if calendar_context is not None:
            calendar_context["payload_digest"] = digest(name, args)
        try:
            self.store.propose(
                task,
                name,
                args,
                allowed,
                revision_id=revision["id"] if revision else None,
                calendar_plan=calendar_context,
                source_current=messages_current,
                mail_contact=mail_contact,
                require_review=context_reduced,
            )
        except contacts.RecipientAmbiguity as question:
            if not messages_current():
                raise ProviderError("text-authority-changed") from None
            return self._reply(
                task, question.question(account["preferences"]), presentation=question.presentation()
            )
        except InvalidMailDestination as error:
            if not messages_current():
                raise ProviderError("text-authority-changed") from None
            if revision:
                revisions.awaiting_details(self.store, revision)
                return self._reply(task, revisions.replacement_clarification(revision, error))
            reply, presentation = contacts.destination_clarification(name, text, account["preferences"])
            return self._reply(task, reply, presentation=presentation)
        except ProviderError as error:
            if error.code == contacts.ANSWER_UNAVAILABLE:
                return self._reply(task, contacts.ANSWER_REPLY)
            if error.code != contacts.CONFIRMATION_NEEDED:
                raise
            return self._reply(task, contacts.CONFIRMATION_REPLY)

    def _external_conversation(self, task, account, text, selection, messages_current):
        """Use a selected read schema and the existing exact review path."""
        account_id = account["id"]
        if selection.status != "selected":
            return self._reply(task, self.external_selection_reply(selection))
        if question := self.external_input_question(selection, text):
            return self._reply(task, question)
        operation = selection.operation.name
        spec = BY_PROVIDER[selection.operation.provider]
        error_code = spec.error_prefix + "-connection-changed"
        if spec.metadata_retention == "transient-only":
            return self._reply(
                task,
                f"Open your normal local VANCE Studio to review this {spec.label} read. Its result isn't saved or sent by text.",
            )
        exact = self.exact_owner_read_action(selection, account_id, text)

        def binding_current():
            if exact is not None:
                return self.exact_owner_read_source_current(
                    account_id, task["args"].get("event_id"), text
                ) and self.exact_owner_read_binding_current(selection, account_id)
            return self.external_binding_current(account_id, operation, selection.connection_revision)

        if exact is not None:
            # Do not reserve model usage or wait for a starting/unavailable
            # model to restate a fully anchored owner literal.
            if not self.store.current(task) or not binding_current():
                raise ProviderError(error_code)
            if not messages_current():
                raise ProviderError("text-authority-changed")
            plan = {"action": exact}
        else:
            from .model_readiness import available

            if not available(self.reasoner):
                return self.store.defer_reasoning(task)
            if not self.store.reserve_reasoning(account_id, task["id"], self.daily_model_calls):
                raise ProviderError("reasoning-usage-limit")
            started = time.monotonic()
            plan, usage = self.reasoner.respond(
                history=[{"role": "user", "content": text, "created": task["created"]}],
                memories=[],
                **selection.model_context(),
                now=utc(self.store.clock()),
                timezone=account["timezone"],
                wording_profile=effective_profile(account["preferences"], "sms"),
                channel="sms",
            )
            self.store.record_usage(
                task,
                "reasoning-tokens",
                units=usage.get("total_tokens"),
                unit="token",
                latency_ms=(time.monotonic() - started) * 1000,
                outcome="completed",
            )
        if not self.store.current(task) or not binding_current():
            raise ProviderError(error_code)
        if not messages_current():
            raise ProviderError("text-authority-changed")
        action = plan.get("action")
        if action is None:
            return self._reply(
                task,
                "I couldn't prepare the exact "
                + spec.label
                + " read. "
                + self.external_details_reply(selection),
            )
        try:
            name, args = self.check_external_action(selection, account_id, text, action)
        except ProviderError as error:
            if error.code in {
                "canvas-course-id-unconfirmed",
                "workspace-owner-details-unconfirmed",
                *(
                    item.error_prefix + "-owner-details-unconfirmed"
                    for item in READ_PROVIDERS
                    if item.plan_module
                ),
            }:
                if exact is not None and (not self.store.current(task) or not binding_current()):
                    raise ProviderError(error_code) from None
                if exact is not None and not messages_current():
                    raise ProviderError("text-authority-changed") from None
                return self._reply(task, self.external_details_reply(selection))
            raise
        if exact is not None and (not self.store.current(task) or not binding_current()):
            raise ProviderError(error_code)
        if exact is not None and not messages_current():
            raise ProviderError("text-authority-changed")
        if not self.store.propose(
            task,
            name,
            args,
            self.store.permitted(account_id, name, args),
            **self.external_proposal_kwargs(selection),
            source_current=lambda: messages_current() and binding_current(),
            require_review=plan.get("host_context_reduced") is True,
        ):
            raise ProviderError(error_code)

    def _action_authorized(self, task):
        from .calendar_plan import validate_dispatch

        if self.owner_offline:
            from .offline_owner import review_task_current

            with self.store.read_db() as db:
                if not review_task_current(self, db, task):
                    return False

        try:
            validate_dispatch(self.store, task)
        except ProviderError:
            return False
        args = task["args"]
        if args.get("name")=="calendar.cancel" or "calendar_cancel_source" in args:
            from .studio_calendar_cancel import binding_current

            if not binding_current(self,task["account_id"],args):
                return False
        if args.get("name")=="briefing.prepare" or "briefing_now_source" in args:
            from .studio_briefing_now import binding_current
            if args.get("name")!="briefing.prepare" or not binding_current(self,task["account_id"],args):
                return False
        if "lead_send_source" in args:
            from .studio_lead_send import binding_current
            if not binding_current(self,task["account_id"],args):
                return False
        if "draft_send_source" in args:
            from .studio_mail_drafts import grant_ready
            if not grant_ready(self,task["account_id"]):
                return False
        if "task_reminder_source" in args:
            from .studio_task_reminder import binding_current
            if not binding_current(self,task["account_id"],args):
                return False
        if "task_calendar_source" in args:
            from .studio_task_calendar import binding_current
            if not binding_current(self,task["account_id"],args):
                return False
        if "gmail_calendar_source" in args:
            from .gmail_calendar_event import grant_ready

            if not grant_ready(self, task["account_id"]):
                return False
        if "gmail_reminder_source" in args:
            from .gmail_followup_reminder import grant_ready as reminder_grant_ready

            if not reminder_grant_ready(self, task["account_id"]):
                return False
        if "calendar_reminder_source" in args:
            from .studio_calendar_reminder import grant_ready as reminder_grant_ready

            if not reminder_grant_ready(self, task["account_id"]):
                return False
        if "calendar_reschedule_source" in args:
            from .studio_calendar_reschedule import grant_ready as reschedule_grant_ready

            if not reschedule_grant_ready(self, task["account_id"]):
                return False
        if "combined_day_plan" in args:
            from .studio_combined_day_plan import grant_ready as plan_grant_ready

            if not plan_grant_ready(self, task["account_id"]):
                return False
        if "gmail_reply_source" in args:
            from .studio_gmail_reply import grant_ready as reply_grant_ready

            if not reply_grant_ready(self, task["account_id"]):
                return False
        if "calendar_offer" in args:
            from .studio_calendar_offer import grant_ready as offer_grant_ready

            if not offer_grant_ready(self, task["account_id"]):
                return False
        if "calendar_entry" in args:
            from .studio_calendar_entry import grant_ready

            if not grant_ready(self, task["account_id"]):
                return False
        if args.get("name") == "microsoft.todo.task.create":
            from .studio_todo_create import dispatch_current

            return dispatch_current(self, task)
        if args.get("name") == "tasks.task.create":
            from .studio_tasks_create import dispatch_current

            return dispatch_current(self, task)
        if read_target(args.get("name")) is not None:
            external = self.store.external_read_binding(args)
            if external is None or not self.external_binding_current(
                task["account_id"], args["name"], external[1]
            ):
                return False
        approval_binding = task.get("approval_binding")
        if task["approved_until"] is not None and not approval_matches_review(args, approval_binding):
            return False
        binding = approval_binding or args.get("messages_binding")
        if args.get("voice_review_native") and binding is None:
            return False
        if "lead_workflow" in args:
            from .leads import workflow_dispatch_allowed

            if not workflow_dispatch_allowed(self.store, task):
                return False
        if not self.messages_binding_current(task["account_id"], binding):
            return False
        approved = task["approved_until"] is not None and task["approved_until"] > self.store.clock()
        if not approved and (
            self.store.review_required(task)
            or not self.store.permitted(task["account_id"], args["name"], args["arguments"])
        ):
            return False
        return self.store.current(task)

    def _action(self, task, *, transient=None):
        from .presence import COMPANY_CAPABILITIES

        name, args = task["args"]["name"], task["args"]["arguments"]
        if name in {"tasks.task.reschedule", "tasks.task.complete"}:
            raise ProviderError("studio-reschedule-dedicated-review-required")
        if name in INTERNAL_READ_CAPABILITIES or name in COMPANY_CAPABILITIES:
            raise ProviderError("internal-read-not-dispatchable")
        if name == "calendar.plan":
            raise ProviderError("calendar-plan-not-dispatchable")
        from .calendar_plan import validate_dispatch

        self.store.require_action_deadline(task)
        validate_dispatch(self.store, task)
        if not self._action_authorized(task):
            raise ProviderError("permission-missing-or-revoked")
        if name=="briefing.prepare":
            from .studio_briefing_now import execute
            if transient is not None:
                raise ProviderError("briefing-review-changed")
            return execute(self,task)
        if name == "calendar.cancel":
            from .studio_calendar_cancel import execute

            if transient is not None:
                raise ProviderError("calendar-cancellation-review-required")
            return execute(self,task)
        if name == "microsoft.todo.task.create":
            from .studio_todo_create import execute

            if transient is not None:
                raise ProviderError("todo-create-transient-not-allowed")
            return execute(self, task)
        if name == "tasks.task.create":
            from .studio_tasks_create import execute

            if transient is not None:
                raise ProviderError("tasks-create-transient-not-allowed")
            return execute(self, task)
        validate_arguments(self.capabilities[name]["parameters"], args)
        validate_mail_destination(name, args)
        if name in LOCAL_CAPABILITIES:
            return self._local_action(task, name, args)
        if read_target(name) is not None:
            return (
                self._external_action(task, name, args)
                if transient is None
                else self._external_action(task, name, args, transient=transient)
            )
        if self.connector is None:
            raise ProviderError("connection-not-configured")

        from .google import GoogleConnector

        def mark_issuing():
            if not self.store.mark_issuing(task):
                raise ProviderError("permission-expired")

        started = time.monotonic()
        with self.connected(task["account_id"]) as connector:
            dispatch = {}
            if "gmail_reply_source" in task["args"] and not isinstance(connector, GoogleConnector):
                raise ProviderError("reply-source-connector-unavailable")
            if "calendar_reschedule_source" in task["args"] and not isinstance(connector, GoogleConnector):
                raise ProviderError("calendar-selected-update-connector-unavailable")
            if self.capabilities[name]["mutation"]:
                if isinstance(connector, GoogleConnector):
                    # Keep credential and read-only preparation cancellable.
                    dispatch["before_write"] = mark_issuing
                    if "gmail_reply_source" in task["args"]:
                        dispatch["expected_reply_source"] = task["args"]["gmail_reply_source"]
                    if "calendar_reschedule_source" in task["args"]:
                        dispatch["expected_reschedule_source"] = task["args"]["calendar_reschedule_source"]
                    dispatch["before_submit"] = lambda: self.store.require_action_deadline(
                        task, after_reservation=True
                    )
                else:
                    mark_issuing()
            evidence = connector.execute(
                name, args, task["id"], lambda: self._action_authorized(task), **dispatch
            )
        if not isinstance(evidence, Evidence) or not evidence.verified or evidence.operation != name:
            raise ProviderError("provider-result-unverified", uncertain=self.capabilities[name]["mutation"])
        self.store.record_usage(
            task,
            evidence.provider,
            units=1,
            latency_ms=(time.monotonic() - started) * 1000,
            outcome="verified",
        )
        account = self.store.account(task["account_id"])
        reply = render_receipt(
            name,
            evidence,
            args,
            profile=effective_profile(
                account["preferences"], "voice" if "local_review" in task["args"] else "sms"
            ),
            timezone=account["timezone"],
        )
        self.store.finish(task, "verified", result=evidence.as_dict(), reply=reply)

    def _external_action(self, task, name, args, *, transient=None):
        """Shared journal publication for separately admitted read-only providers."""
        account_id = task["account_id"]
        binding = self.store.external_read_binding(task["args"])
        profile = self._external_profile(name)
        if binding is None or profile is None or binding[0] != profile[0]:
            raise ProviderError("external-read-binding-invalid")
        namespace, manager, factory, capabilities, provider = profile
        revision = binding[1]
        spec = BY_NAMESPACE[namespace]
        transient_only = spec.metadata_retention == "transient-only"
        if transient_only:
            from .transient_read import TransientReadSlot

            if type(transient) is not TransientReadSlot or not transient.dispatch_allowed(task):
                raise ProviderError("transient-local-review-required")
        elif transient is not None:
            raise ProviderError("transient-policy-mismatch")
        canvas = namespace == "canvas"
        prefix = spec.error_prefix
        grant = manager.load(account_id) if manager is not None else None
        grant_epoch = getattr(grant, "epoch", None) if canvas else getattr(grant, "account_epoch", None)
        if (
            factory is None
            or grant is None
            or grant.revision != revision
            or grant_epoch != task["args"].get("read_admission_epoch")
            or name not in capabilities
        ):
            raise ProviderError(prefix + "-connection-changed")
        started = time.monotonic()
        connector = factory(account_id, grant)
        connector_type = getattr(spec.contract(), spec.connector)
        if not isinstance(connector, connector_type):
            raise ProviderError(prefix + "-connector-not-configured")
        try:
            evidence = connector.execute(
                name,
                args,
                task["id"],
                lambda: (
                    self._action_authorized(task) and (not transient_only or transient.dispatch_allowed(task))
                ),
            )
        finally:
            connector.close()
        if (
            not isinstance(evidence, Evidence)
            or evidence.verified is not True
            or evidence.provider != provider
            or evidence.operation != name
            or evidence.data.get("account_id") != account_id
            or evidence.data.get("grant_namespace") != namespace
            or evidence.data.get("connection_revision") != revision
            or type(evidence.data.get("admission_epoch")) is not int
            or evidence.data["admission_epoch"] != grant_epoch
            or type(evidence.data.get("account_epoch")) is not int
            or evidence.data.get("account_epoch") != grant_epoch  # Legacy provider admission alias.
        ):
            raise ProviderError(prefix + "-result-unverified")
        if canvas:
            matching = (
                evidence.data.get("institution") == grant.origin
                and evidence.data.get("canvas_user_id") == grant.canvas_user_id
            )
        else:
            matching = evidence.data.get(spec.subject_key) == grant.subject
            if matching and (plan := spec.plan()):
                matching = plan.receipt_matches(grant, args, evidence.data)
        if not matching:
            raise ProviderError(prefix + "-result-unverified")
        # The provider authenticates its own admission; only this host knows
        # the durable account task epoch and can attach it to the receipt.
        evidence.data["task_epoch"] = task["epoch"]
        if transient_only:
            # Adapter's closed display projection is never a durable result or
            # reply. Commit generic verification before offering one live frame.
            adapter = spec.contract()
            audit = adapter.durable_audit_receipt(name, args, evidence)
            projection = adapter.transient_display(name, args, evidence)
            if audit is None or projection is None or not transient.dispatch_allowed(task):
                raise ProviderError(prefix + "-result-unverified")
            with self.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                if not self.store.current(task, _db=db) or not self.external_binding_current(
                    account_id, name, revision
                ):
                    raise ProviderError(prefix + "-connection-changed")
                if not (task["approved_until"] is not None and task["approved_until"] > self.store.clock()):
                    raise ProviderError("permission-missing-or-revoked")
                if not self.store.finish(task, "verified", result=audit, transient_audit=True, _db=db):
                    raise ProviderError(prefix + "-connection-changed")
            transient.publish(projection, audit)
            self.store.record_usage(
                task, provider, units=1, latency_ms=(time.monotonic() - started) * 1000, outcome="verified"
            )
            return
        account = self.store.account(account_id)
        reply = render_receipt(
            name,
            evidence,
            args,
            profile=effective_profile(
                account["preferences"], "voice" if "local_review" in task["args"] else "sms"
            ),
            timezone=account["timezone"],
            allow_fallback=False,
        )
        if not reply:
            raise ProviderError(prefix + "-result-unverified")
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self.store.current(task, _db=db) or not self.external_binding_current(
                account_id, name, revision
            ):
                raise ProviderError(prefix + "-connection-changed")
            if not (
                task["approved_until"] is not None and task["approved_until"] > self.store.clock()
            ) and not self.store.permitted(account_id, name, args, _db=db):
                raise ProviderError("permission-missing-or-revoked")
            if not self.store.finish(task, "verified", result=evidence.as_dict(), reply=reply, _db=db):
                raise ProviderError(prefix + "-connection-changed")
        self.store.record_usage(
            task, provider, units=1, latency_ms=(time.monotonic() - started) * 1000, outcome="verified"
        )

    def _local_action(self, task, name, args):
        if name == "reminder.create" and "local_review" in task["args"]:
            if not getattr(self, "local_reminders_enabled", False):
                raise ProviderError("local-reminders-unavailable")
            from .studio_reminders import commit_approved

            return commit_approved(self, task)
        if name == "reminder.create":
            try:
                at = datetime.fromisoformat(args["at"].replace("Z", "+00:00"))
            except ValueError:
                raise ProviderError("invalid-reminder") from None
            if at.tzinfo is None or not 1 <= len(args["text"]) <= 1200:
                raise ProviderError("invalid-reminder")
            due, local_time, kind, payload = at.timestamp(), None, "reminder", {"text": args["text"]}
        else:
            due, local_time, kind, payload = None, args["local_time"], "briefing", {}
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._action_authorized(task):
                raise ProviderError("permission-missing-or-revoked")
            self.store.require_action_deadline(task, _db=db)
            now = self.store.clock()
            zone = db.execute("SELECT timezone FROM accounts WHERE id=?", (task["account_id"],)).fetchone()[0]
            saved = db.execute("SELECT * FROM schedules WHERE id=?", (task["id"],)).fetchone()
            if saved is None:
                if due is None:
                    assert local_time is not None
                    next_at = next_occurrence(local_time, zone, now)
                elif now < due < now + 366 * 86400:
                    next_at = due
                else:
                    raise ProviderError("invalid-reminder")
                enabled = True
                db.execute(
                    "INSERT INTO schedules(id,account_id,kind,args,local_time,next_at) VALUES(?,?,?,?,?,?)",
                    (task["id"], task["account_id"], kind, encode(payload), local_time, next_at),
                )
            else:
                # An older worker could have committed the schedule before its confirmation.
                if (
                    saved["account_id"] != task["account_id"]
                    or saved["kind"] != kind
                    or saved["local_time"] != local_time
                    or json.loads(saved["args"]) != payload
                    or (due is not None and saved["next_at"] != due)
                ):
                    raise ProviderError("local-schedule-conflict")
                next_at, enabled = saved["next_at"], bool(saved["enabled"])
            if not self.store.finish(
                task,
                "verified",
                result={"schedule_id": task["id"], "next_at": utc(next_at), "enabled": enabled},
                reply=schedule_status(kind, enabled, next_at, now, zone),
                _db=db,
            ):
                raise ProviderError("local-schedule-authority-changed")

    def tick_schedules(self):
        now = self.store.clock()
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            from .company_controls import tick

            tick(self.store, db, now)
            rows = db.execute(
                "SELECT s.*,a.timezone FROM schedules s JOIN accounts a ON a.id=s.account_id "
                "WHERE s.enabled=1 AND s.next_at<=? AND a.enabled=1",
                (now,),
            ).fetchall()
            from .studio_briefing_time import tick_revision
            for row in rows:
                revised, revised_next = tick_revision(self, db, row, now) if row["kind"] == "briefing" else ("legacy", None)
                if revised == "unavailable":
                    continue
                if revised == "skip":
                    db.execute("UPDATE schedules SET next_at=? WHERE id=?",(revised_next,row["id"]))
                    continue
                self.store._enqueue(
                    db,
                    row["account_id"],
                    row["kind"],
                    json.loads(row["args"]),
                    identity(row["id"], row["next_at"]),
                    parent=row["id"],
                )
                if row["local_time"]:
                    next_at = revised_next if revised == "ready" else next_occurrence(row["local_time"], row["timezone"], now)
                    db.execute("UPDATE schedules SET next_at=? WHERE id=?", (next_at, row["id"]))
                else:
                    db.execute("UPDATE schedules SET enabled=0 WHERE id=?", (row["id"],))

    def _briefing(self, task, *, on_demand=None):
        account_id = task["account_id"]
        binding = self.store.scheduled_message_binding(account_id, task["id"])
        channel = self.messages.get(account_id)
        from .studio_briefing_time import occurrence_route_current

        def route_current(db=None):
            if on_demand is not None:
                from .studio_briefing_now import current_for_task
                return current_for_task(self,task,db)
            if not (binding is None or (channel is not None and channel.current(binding))):
                return False
            if db is not None:
                return occurrence_route_current(db, account_id, task["id"])
            with self.store.read_db() as check_db:
                return occurrence_route_current(check_db, account_id, task["id"])

        if not route_current():
            self.store.finish(task, "failed", error="scheduled-route-unavailable")
            return
        self.sync_google_disconnect(account_id)
        start = datetime.fromtimestamp(self.store.clock(), timezone.utc)
        args = on_demand["query"] if on_demand is not None else {
            "calendar_id": "primary",
            "time_min": start.isoformat(),
            "time_max": (start + timedelta(days=1)).isoformat(),
        }

        def briefing_preferences(db):
            row = db.execute("SELECT preferences FROM accounts WHERE id=?", (account_id,)).fetchone()
            return json.loads(row["preferences"])

        def selected_categories(preferences):
            return briefing_categories(preferences.get("briefing_categories"))

        def authorized():
            if not route_current():
                return False
            with self.store.read_db() as db:
                return (
                    (on_demand is None or on_demand["calendar_enabled"])
                    and "meetings" in selected_categories(briefing_preferences(db))
                    and self.store.current(task, _db=db)
                    and self.store.permitted(account_id, "calendar.list", args, _db=db)
                )

        evidence = None
        if self.connector and "calendar.list" in self.capabilities and authorized():
            try:
                with self.connected(account_id) as connector:
                    evidence = connector.execute("calendar.list", args, task["id"], authorized)
            except ProviderError:
                pass
        with self.store.read_db() as db:
            preferences = briefing_preferences(db)
            enabled = public_briefing.enabled_providers(preferences, selected_categories(preferences))
        snapshots = []
        for provider in enabled:
            if not route_current():
                break
            with self.store.read_db() as db:
                preferences = briefing_preferences(db)
                if not self.store.current(task, _db=db):
                    break
                if provider not in public_briefing.enabled_providers(
                    preferences, selected_categories(preferences)
                ):
                    continue
            snapshots.append(public_briefing.retrieve(provider, self.store.clock))
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self.store.current(task, _db=db):
                self.store.finish(task, "cancelled", error="briefing-authority-changed", _db=db)
                return
            if not route_current(db):
                self.store.finish(task, "failed", error="scheduled-route-unavailable", _db=db)
                return
            instant = datetime.fromtimestamp(self.store.clock(), timezone.utc)
            now = instant.timestamp()
            preferences = briefing_preferences(db)
            categories = selected_categories(preferences)
            source = (
                calendar_briefing_source(evidence, args["calendar_id"], now)
                if "meetings" in categories
                else None
            )
            sources = (
                [source] if source and self.store.permitted(account_id, "calendar.list", args, _db=db) else []
            )
            has_calendar = bool(sources)
            enabled = public_briefing.enabled_providers(preferences, categories)
            sources.extend(
                snapshot
                for snapshot in snapshots
                if snapshot["provider"] in enabled and public_briefing.current(snapshot, now)
            )
            generated_at = instant.isoformat()
            if "business" in categories:
                business = leads.briefing_source(
                    db,
                    self.store,
                    account_id,
                    generated_at,
                    include_google=(on_demand is None or on_demand["google_leads"]) and privacy.google_reply_current(db, self.local_token_store, account_id),
                )
                if business is not None and (on_demand is None or business==leads.briefing_source(db,self.store,account_id,generated_at)):
                    sources.append(business)
            activity = []
            result = {"sources": sources, "generated_at": generated_at, "categories": categories}
            if "completed" in categories:
                activity = self.store.briefing_activity(db, account_id, now)
                if on_demand is not None and on_demand["google_binding"] is None:
                    activity=[item for item in activity if not str(item.get("operation","")).startswith(("gmail.","calendar.","tasks.","drive.","forms.","docs.","sheets.","slides.","chat.","youtube."))]
                result["completed_event_ids"] = [item["event_id"] for item in activity]
            reply = render_briefing(sources, activity, now, categories=categories)
            if has_calendar:
                result["calendar_query"] = args
            if on_demand is not None:
                from .studio_briefing_now import VERSION,audit_detail
                result.update(version=VERSION,verified=True)
                if not route_current(db) or not self.store.briefing_snapshot_current(db,account_id,result,preferences,now,reply=reply):
                    raise ProviderError("briefing-snapshot-unverified")
                if not self.store.finish(task,"verified",result=result,reply=reply,_db=db):
                    raise ProviderError("briefing-snapshot-unverified")
                db.execute("INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'studio-briefing-now-verified',?,?)",(account_id,task["id"],audit_detail(task,result,reply),now))
            else:
                self.store.finish(task, "verified", result=result, reply=reply, _db=db)

    def _sms(self, task):
        self.sync_google_disconnect(task["account_id"])
        self.sync_canvas_connection(task["account_id"])
        if "messages_binding" in task["args"]:
            return self._send_message(task)
        account = self.store.account(task["account_id"])
        requires_authorization = (
            getattr(self.sms_adapter, "requires_bandwidth_request_authorization", False) is True
        )
        decision = self.store.prepare_sms(task, require_bandwidth_request=requires_authorization)
        if not decision["allowed"]:
            if decision["reason"] in {
                "status-reply-retired",
                "briefing-reply-retired",
                "scheduled-reply-retired",
            }:
                return
            if decision["reason"] in {"contact-revoked", "work-notice-stale", REVIEW_CONTACT_STALE}:
                raise ProviderError(decision["reason"])
            return self.store.finish(
                task,
                "waiting",
                error=decision["reason"],
                retry_at=decision["next_at"] or self.store.clock() + 300,
            )
        started = time.monotonic()
        provider = account.get("sms_provider", "twilio")
        if provider == "twilio":
            self.store.record_usage(task, "twilio-attempt", units=1, unit="attempt", outcome="requested")
        try:
            adapter = self.sms_adapter(task["account_id"])
            privacy.require_sms_submission(
                self.store,
                self.local_token_store,
                task,
                canvas_manager=self.canvas_manager,
                external_read_managers=self.external_read_managers,
            )
            receipt = adapter.submit(
                account=account["provider_account"],
                sender=account["number"],
                recipient=account["owner"],
                body=task["args"]["body"],
                operation=task["id"],
            )
        except ProviderError as error:
            if error.code == "bandwidth-pacing-deferred":
                return
            raise
        except Exception:
            raise ProviderError("sms-submission-uncertain", uncertain=True) from None
        if receipt is None:
            raise ProviderError("sms-submission-uncertain", uncertain=True)
        latency_ms = (time.monotonic() - started) * 1000
        # Keep validated acceptance available even if the worker exits during usage accounting.
        if self.store.finish(task, "submitted", result={"external_id": receipt, "delivery": "unknown"}):
            self.store.record_usage(task, provider, units=1, unit="message", latency_ms=latency_ms)

    def _send_message(self, task):
        channel = self.messages.get(task["account_id"])
        if channel is None:
            raise ProviderError("imessage-binding-unavailable")
        binding = task["args"]["messages_binding"]
        if channel.transport == "Telegram":
            due = channel.next_send_at()
            if due is not None and self.store.clock() < due:
                if not channel.current(binding) or not self.store.defer_telegram_pacing(task, binding, due):
                    raise ProviderError("telegram-pacing-defer-unverified")
                return
        provider_message_id = channel.provider_message_id(task["id"])
        require_native_receipt = getattr(channel, "require_native_receipt", False)
        decision = None

        def authorize():
            nonlocal decision

            def check_reply(db):
                privacy.require_google_reply_current(db, self.local_token_store, task["account_id"])
                privacy.require_canvas_reply_current(db, self.canvas_manager, task["account_id"])
                privacy.require_external_read_reply_current(
                    db, self.external_read_managers, task["account_id"]
                )

            decision = self.store.prepare_sms(
                task,
                source_current=lambda: channel.current(binding),
                source_owner=channel.owner,
                native_message_id=provider_message_id,
                imessage_native_required=require_native_receipt,
                require_rcs_submission=getattr(channel, "require_rcs_submission", False),
                check_reply=check_reply,
            )
            return decision["allowed"]

        try:
            accepted = channel.submit(binding, task["id"], task["args"]["body"], authorize)
        except ProviderError:
            if require_native_receipt and decision and decision["allowed"]:
                raise ProviderError("imessage-native-acceptance-unverified", uncertain=True) from None
            raise
        if decision is None:
            raise ProviderError(channel.transport.lower() + "-binding-refused")
        if not decision["allowed"]:
            if decision["reason"] in {
                "status-reply-retired",
                "briefing-reply-retired",
                "scheduled-reply-retired",
            }:
                return
            if decision["reason"] in {"contact-revoked", "work-notice-stale", REVIEW_CONTACT_STALE}:
                raise ProviderError(decision["reason"])
            return self.store.finish(
                task,
                "waiting",
                error=decision["reason"],
                retry_at=decision["next_at"] or self.store.clock() + 300,
            )
        if require_native_receipt:
            # The relay records causal acceptance through its trusted resolver.
            # An accepted or terminal event that already won this lease survives.
            self.store.finish(task, "uncertain", error="imessage-native-acceptance-unverified")
            return
        if accepted is not True:
            raise ProviderError(channel.transport.lower() + "-submission-uncertain", uncertain=True)
        if channel.transport == "Telegram":
            receipt = channel.accepted_receipt(task["id"])
            if receipt is None:
                raise ProviderError("telegram-acceptance-unverified", uncertain=True)
            provider_message_id = str(receipt["provider_message_id"])
        self.store.finish(
            task,
            "submitted",
            result={
                "dispatch_id": task["id"],
                "delivery": "unknown",
                "transport": channel.transport,
                **({"provider_message_id": provider_message_id} if provider_message_id is not None else {}),
            },
        )

    def _sms_audit(self, task):
        if self.store.account(task["account_id"]).get("sms_provider", "twilio") != "twilio":
            return self.store.finish(
                task, "verified", result={"cost_status": "unavailable", "provider": "bandwidth"}
            )
        adapter = self.sms_adapter(task["account_id"])
        message = adapter._fetch(task["args"]["receipt"])
        if not adapter._message_matches(message) or getattr(message, "sid", None) != task["args"]["receipt"]:
            raise ProviderError("sms-receipt-mismatch")
        cost = getattr(message, "price", None)
        currency = getattr(message, "price_unit", None)
        self.store.record_usage(
            task,
            "twilio-billing",
            unit="provider-charge",
            cost=str(cost) if cost is not None else None,
            currency=currency,
            outcome="retrieved",
        )
        self.store.finish(
            task,
            "verified",
            result={
                "external_id": message.sid,
                "retrieved_at": utc(self.store.clock()),
                "price": str(cost) if cost is not None else None,
                "currency": currency,
                "segments": getattr(message, "num_segments", None),
                "cost_status": "known" if cost is not None else "pending",
            },
        )

    def _claim(self, *, action_slots=None, active_action_accounts=()):
        if self.owner_offline:
            return None
        for channel in self.messages.values():
            refresh = getattr(channel, "refresh_if_due", None)
            if callable(refresh):
                refresh()
        self.store.heartbeat()
        self.tick_schedules()
        return self.store.claim(action_slots=action_slots, active_action_accounts=active_action_accounts)

    def run_once(self):
        task = self._claim()
        if task is None:
            return False
        self._run_task(task)
        return True

    def run_telegram_once(self, account_id):
        """Bounded dedicated fallback worker; never claim old carrier work or schedules."""
        channel = self.messages.get(account_id)
        if channel is None or channel.transport != "Telegram" or self.owner_offline:
            return False
        binding = channel.binding()
        if binding is None:
            return False
        self.store.heartbeat()
        task = self.store.claim(route_scope=(account_id, binding))
        if task is None:
            return False
        self._run_task(task)
        return True

    def run_worker(self, stop):
        """Run bounded connector actions alongside the serial text worker."""
        with ThreadPoolExecutor(
            max_workers=CONNECTOR_ACTION_SLOTS, thread_name_prefix="vance-action"
        ) as actions:
            pending: dict[Future, dict] = {}
            while not stop.is_set():
                for future, action in tuple(pending.items()):
                    if future.done():
                        future.result()
                        del pending[future]
                    elif action["kind"] == "action" and not stop.is_set():
                        status = self.store.claim_status_for(action)
                        if status is not None:
                            self._run_task(status, status_only=True)
                if stop.is_set():
                    break
                task = self._claim(
                    action_slots=CONNECTOR_ACTION_SLOTS - len(pending),
                    active_action_accounts=tuple(action["account_id"] for action in pending.values()),
                )
                if task is None:
                    stop.wait(0.25 if pending else 1)
                elif task.get("connector_lane"):
                    pending[actions.submit(self._run_task, task)] = task
                else:
                    self._run_task(task)
            for future in pending:
                future.result()

    def _status_conversation(self, task):
        from .work_status import respond

        account_id, args = task["account_id"], task["args"]
        binding = args.get("messages_binding")
        channel = self.messages.get(account_id)
        if binding is not None and (channel is None or not channel.current(binding)):
            raise ProviderError("text-authority-changed")
        self.sync_google_disconnect(account_id)
        status = respond(
            self.store,
            self.store.account(account_id),
            args["text"],
            args["event_id"],
            channel="sms",
            followup=args.get("status_followup"),
            bound_target=args.get("status_target"),
        )
        if status is None:
            raise ProviderError("work-status-not-explicit")
        reply, evidence = status
        self._reply(task, reply, presentation={"work_status": evidence})

    def _run_task(self, task, *, status_only=False, transient=None):
        if self.owner_offline:
            from .offline_owner import review_task_current

            with self.store.read_db() as db:
                if not review_task_current(self, db, task):
                    return
        try:
            self.sync_canvas_connection(task["account_id"])
            if status_only and task["kind"] not in {"conversation", "sms"}:
                raise ProviderError("not-a-status-task")
            if (
                task["kind"] == "action"
                and task["approved_until"] is not None
                and task.get("action_digest") is None
            ):
                raise ProviderError("approval-payload-unverified")
            if not self.store.current(task):
                raise ProviderError("permission-revision-changed")
            if task["kind"] == "conversation":
                if status_only:
                    self._status_conversation(task)
                else:
                    self._conversation(task)
            elif task["kind"] == "action":
                if transient is None:
                    self._action(task)
                else:
                    self._action(task, transient=transient)
            elif task["kind"] == "revision_reconcile":
                revisions.reconcile(self, task)
            elif task["kind"] == "google_recheck":
                from .work_status import run_spoken_recheck

                run_spoken_recheck(self, task)
            elif task["kind"] == "sms":
                self._sms(task)
            elif task["kind"] == "sms_audit":
                self._sms_audit(task)
            elif task["kind"] == "reminder":
                self._reply(task, "Reminder: " + task["args"]["text"])
            elif task["kind"] == "briefing":
                self._briefing(task)
            else:
                raise ProviderError("unsupported-task-kind")
        except ProviderError as exc:
            live = self.store.task(task["id"])
            with self.store.db() as db:
                corrected_inflight = live["stage"] == "issuing" and revisions.held(db, task["id"])
            failure = (
                ProviderError("correction-awaiting-reconciliation", uncertain=True)
                if corrected_inflight
                else exc
            )
            if task["kind"] == "revision_reconcile":
                with self.store.db() as db:
                    db.execute(
                        "UPDATE action_revisions SET error=? WHERE id=? AND account_id=? "
                        "AND state='reconcile-required'",
                        (failure.code, task["args"]["revision_id"], task["account_id"]),
                    )
            retry = (
                failure.retryable
                and not failure.uncertain
                and task["attempts"] < 3
                and not self.store.cancellation_requested(task["account_id"], task["id"])
            )
            if retry and task["kind"] == "conversation" and failure.code == "reasoning-deadline-exceeded":
                retry_at = self.store.clock() + 2 ** task["attempts"]
                if retry_at < task["expires"]:
                    self.store.queue_reasoning_retry(task, retry_at)
                    return
                retry = False
            state = "uncertain" if failure.uncertain else ("waiting" if retry else "failed")
            write_failed_after_issuing = state == "failed" and google_write_issuing(live)
            tokens = self.local_token_store
            dispatch = None
            if write_failed_after_issuing:
                if isinstance(failure, GoogleWriteRateLimited):
                    dispatch = "rate-limited"
                elif tokens is not None and task["id"] in tokens.unsent_operation_ids(
                    task["account_id"], [task["id"]]
                ):
                    dispatch = "not-submitted"
            if retry or task["kind"] in ("sms", "sms_audit", "google_recheck"):
                message = None
            elif task["kind"] == "action" and (
                failure.code == ACTION_EXPIRED_BEFORE_DISPATCH
                or (failure.code == "expired" and live["stage"] == "ready")
            ):
                message = render_event(
                    "status_request_expired",
                    preferences=self.store.account(task["account_id"])["preferences"],
                )
            elif (
                task["kind"] == "conversation"
                and failure.code in MODEL_FAILURE_EVENTS
                and not failure.uncertain
            ):
                message = render_event(
                    MODEL_FAILURE_EVENTS[failure.code],
                    preferences=self.store.account(task["account_id"])["preferences"],
                )
            elif (
                failure.code == "calendar-version-changed"
                and task["kind"] == "action"
                and task["args"]["name"] in {"calendar.update","calendar.cancel"}
            ):
                message = render_event(
                    "calendar_review_stale", preferences=self.store.account(task["account_id"])["preferences"]
                )
            elif failure.code == "calendar-coverage-incomplete" and task["kind"] == "action":
                message = render_event(
                    "calendar_coverage_incomplete",
                    preferences=self.store.account(task["account_id"])["preferences"],
                )
            elif (
                task["kind"] == "action"
                and live["stage"] == "ready"
                and failure.code == "google-oauth-client-rejected"
                and not failure.uncertain
            ):
                message = render_event(
                    "google_client_setup_failed",
                    preferences=self.store.account(task["account_id"])["preferences"],
                )
            elif task["kind"] == "revision_reconcile" and task["args"].get("calendar_refresh"):
                message = render_event(
                    "calendar_refresh_guests_changed"
                    if failure.code == "calendar-refresh-guests-changed"
                    else "calendar_refresh_unverified",
                    preferences=self.store.account(task["account_id"])["preferences"],
                )
            elif failure.code == "approval-payload-unverified":
                message = render_event(
                    "approval_payload_unverified",
                    preferences=self.store.account(task["account_id"])["preferences"],
                )
            elif write_failed_after_issuing:
                preferences = self.store.account(task["account_id"])["preferences"]
                event = {
                    "rate-limited": "status_write_rate_limited",
                    "not-submitted": "status_write_not_submitted",
                }.get(dispatch or "")
                message = (
                    render_event(event, preferences=preferences)
                    if event
                    else render_event("uncertain", UNCONFIRMED_WRITE_DETAIL, preferences)
                )
            else:
                message = render_event(
                    "uncertain" if failure.uncertain else "failed",
                    "The activity view has the details. I won't resend an uncertain action."
                    if failure.uncertain
                    else "Check the activity view for the reason before trying again.",
                    preferences=self.store.account(task["account_id"])["preferences"],
                )
            self.store.finish(
                task,
                state,
                result={"dispatch": dispatch} if dispatch else None,
                error=failure.code,
                retry_at=self.store.clock() + 2 ** task["attempts"] if retry else None,
                reply=message,
            )
            if task["kind"] == "sms" and failure.code == "google-reply-pending":
                # The transport refused before writing. Release its issuing reservation
                # before cleanup so disconnect can cancel it without an uncertain send.
                try:
                    self.sync_google_disconnect(task["account_id"])
                except sqlite3.OperationalError:
                    pass  # A later dispatch will check the marker again.
        except Exception:
            # Unknown write failures remain uncertain. No raw exception (may include provider data) in logs.
            current = self.store.task(task["id"])
            uncertain = current["stage"] == "issuing"
            self.store.finish(
                task,
                "uncertain" if uncertain else "failed",
                error="internal-error",
                reply=None
                if task["kind"] in ("sms", "sms_audit", "google_recheck")
                else f"I couldn't verify that request. Task {task['id']} needs review.",
            )
