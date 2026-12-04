"""Metadata-only integration contracts and deterministic, account-scoped selection.

The catalog does not connect, authorize, execute, reconcile, or consume provider
content. Callers supply only authenticated owner text and independently resolved
access information. The executor remains authoritative for arguments, approvals,
connection revisions, and receipts. Candidate and fixture registrations are not
claims of production connectivity.
"""

from copy import deepcopy
from dataclasses import dataclass
import json
import re
import unicodedata

from .calendar_plan import model_capabilities
from .canvas_provider import CAPABILITIES as CANVAS_CAPABILITIES
from .google import CAPABILITIES
from .policy import unquoted_instructions

_ID = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
_OPERATION = re.compile(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+\Z")
_MAX_QUERY = 4096
_MAX_CHOICES = 8


def _words(value):
    return tuple(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))


def _contains(words, alias):
    target = _words(alias)
    size = len(target)
    return bool(size and any(words[index : index + size] == target for index in range(len(words) - size + 1)))


def _aliases(values):
    if (
        type(values) is not tuple
        or not values
        or any(type(value) is not str or not _words(value) or len(value) > 120 for value in values)
    ):
        raise ValueError("invalid-catalog-aliases")
    return values


@dataclass(frozen=True)
class AppContract:
    app_id: str
    provider: str
    label: str
    aliases: tuple[str, ...]

    def __post_init__(self):
        if not _ID.fullmatch(self.app_id) or not _ID.fullmatch(self.provider):
            raise ValueError("invalid-catalog-app")
        _aliases((self.label,))
        _aliases(self.aliases)


@dataclass(frozen=True)
class ReceiptContract:
    """Descriptive contract for the existing verification boundary, not proof."""

    data_fields: tuple[str, ...]
    verification: str
    external_id_required: bool = False


@dataclass(frozen=True)
class OperationContract:
    name: str
    app_id: str
    provider: str
    description: str
    parameters_json: str
    scopes: frozenset[str]
    permission: str
    receipt: ReceiptContract
    aliases: tuple[str, ...]
    implementation: str = "pilot"

    def __post_init__(self):
        if not _OPERATION.fullmatch(self.name) or not self.name.startswith(self.app_id + "."):
            raise ValueError("invalid-catalog-operation")
        if self.permission not in {"read", "exact-review"} or self.implementation not in {
            "pilot",
            "candidate",
            "fixture",
        }:
            raise ValueError("invalid-catalog-classification")
        _aliases(self.aliases)
        schema = json.loads(self.parameters_json)
        if (
            type(schema) is not dict
            or schema.get("type") != "object"
            or schema.get("additionalProperties") is not False
            or type(schema.get("properties")) is not dict
            or type(schema.get("required")) is not list
            or not set(schema["required"]) <= schema["properties"].keys()
        ):
            raise ValueError("catalog-open-arguments")
        if not self.description or not self.receipt.verification or not self.receipt.data_fields:
            raise ValueError("catalog-incomplete-contract")

    @classmethod
    def from_capability(cls, name, app, capability, receipt, aliases, *, implementation="pilot"):
        if type(capability.get("mutation")) is not bool:
            raise ValueError("invalid-catalog-mutation")
        return cls(
            name,
            app.app_id,
            app.provider,
            capability["description"],
            json.dumps(capability["parameters"], sort_keys=True, separators=(",", ":"), allow_nan=False),
            frozenset(capability.get("scopes", ())),
            "exact-review" if capability["mutation"] else "read",
            receipt,
            aliases,
            implementation,
        )

    def capability(self):
        """Return a fresh schema. No account reference or permissions enter the prompt."""
        return {
            "description": self.description,
            "parameters": json.loads(self.parameters_json),
            "scopes": sorted(self.scopes),
            "mutation": self.permission == "exact-review",
        }


@dataclass(frozen=True)
class AccountAccess:
    """Host-provided snapshot; never derive scopes, identity or permission from text."""

    owner_id: str
    provider: str
    account_ref: str
    label: str
    aliases: tuple[str, ...]
    scopes: frozenset[str]
    operations: frozenset[str]
    connected: bool
    revision: int

    def __post_init__(self):
        if not self.owner_id or not self.account_ref or not _ID.fullmatch(self.provider):
            raise ValueError("invalid-catalog-account")
        _aliases((self.label,))
        _aliases(self.aliases)
        if (
            type(self.connected) is not bool
            or type(self.operations) is not frozenset
            or type(self.scopes) is not frozenset
            or type(self.revision) is not int
            or self.revision < 0
        ):
            raise ValueError("invalid-catalog-access")


@dataclass(frozen=True)
class SelectionContext:
    owner_id: str
    accounts: tuple[AccountAccess, ...]
    allowed_operations: frozenset[str]
    preferred_app: str | None = None
    preferred_account: str | None = None

    def __post_init__(self):
        if (
            not self.owner_id
            or type(self.accounts) is not tuple
            or type(self.allowed_operations) is not frozenset
        ):
            raise ValueError("invalid-catalog-context")
        refs = [
            (account.provider, account.account_ref)
            for account in self.accounts
            if account.owner_id == self.owner_id
        ]
        if len(refs) != len(set(refs)):
            raise ValueError("duplicate-catalog-account")
        if self.preferred_account is not None and self.preferred_app is None:
            raise ValueError("account-context-requires-app")


@dataclass(frozen=True)
class Availability:
    operation: str
    implementation: str
    state: str
    account_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class Selection:
    status: str
    reason: str
    app_id: str | None = None
    account_ref: str | None = None
    operation: OperationContract | None = None
    choices: tuple[str, ...] = ()
    connection_revision: int | None = None

    def matches_operation(self, name, account_ref, connection_revision):
        """Route consistency check after host compilation, not authorization."""
        return (
            self.status == "selected"
            and self.operation is not None
            and self.operation.name == name
            and self.account_ref == account_ref
            and type(connection_revision) is int
            and self.connection_revision == connection_revision
        )

    def model_context(self):
        """Only the selected exact contract and corresponding reference slice.

        Calendar actions retain the established calendar.plan compiler schema.
        Non-selected results return no external operations. The caller may
        still include its independently scoped internal conversation tools.
        """
        raw = (
            {self.operation.name: self.operation.capability()}
            if self.status == "selected" and self.operation is not None
            else {}
        )
        capabilities = model_capabilities(raw)
        return {"capabilities": capabilities, "catalog_capabilities": deepcopy(capabilities)}


class IntegrationCatalog:
    def __init__(self, apps, operations, *, allow_fixtures=False):
        apps, operations = tuple(apps), tuple(operations)
        self._apps = {app.app_id: app for app in apps}
        self._operations = {operation.name: operation for operation in operations}
        if len(self._apps) != len(apps) or len(self._operations) != len(operations):
            raise ValueError("duplicate-catalog-contract")
        for operation in self._operations.values():
            app = self._apps.get(operation.app_id)
            if app is None or app.provider != operation.provider:
                raise ValueError("catalog-provider-mismatch")
        self._allow_fixtures = allow_fixtures is True

    @property
    def apps(self):
        return tuple(self._apps[name] for name in sorted(self._apps))

    @property
    def operations(self):
        return tuple(self._operations[name] for name in sorted(self._operations))

    def _implemented(self, operation):
        return operation.implementation == "pilot" or (
            self._allow_fixtures and operation.implementation == "fixture"
        )

    def _accounts(self, app, context):
        return [
            account
            for account in context.accounts
            if account.owner_id == context.owner_id and account.provider == app.provider
        ]

    def _eligible(self, operation, account, context):
        return (
            self._implemented(operation)
            and account.connected is True
            and operation.name in context.allowed_operations
            and operation.name in account.operations
            and operation.scopes <= account.scopes
        )

    def availability(self, operation_name, context):
        operation = self._operations[operation_name]
        if not self._implemented(operation):
            return Availability(operation_name, operation.implementation, "not-implemented")
        if operation_name not in context.allowed_operations:
            return Availability(operation_name, operation.implementation, "outside-context")
        accounts = self._accounts(self._apps[operation.app_id], context)
        if context.preferred_app == operation.app_id and context.preferred_account is not None:
            accounts = [account for account in accounts if account.account_ref == context.preferred_account]
        refs = tuple(
            sorted(account.account_ref for account in accounts if self._eligible(operation, account, context))
        )
        return Availability(
            operation_name, operation.implementation, "available" if refs else "unavailable", refs
        )

    def select(self, owner_text, context, *, exact_app_id=None):
        if type(owner_text) is not str or len(owner_text) > _MAX_QUERY:
            return Selection("no-match", "unrecognized-request")
        # Literal message/subject/title data is not a request to open another
        # app. Discovery must not repurpose an outgoing payload as instructions.
        words = _words(unquoted_instructions(owner_text))
        if not words:
            return Selection("no-match", "unrecognized-request")
        explicit = [
            app
            for app in self.apps
            if any(
                _contains(words, alias)
                for alias in (app.aliases if app.app_id in {"linear", "asana"} else (*app.aliases, app.label))
            )
        ]
        # The host may supply an app only after its closed full-literal plan
        # parser has succeeded. An exact Outlook Calendar request contains the
        # generic word "calendar", but is not a request for Google Calendar.
        # This does not infer a provider from model text or resolve compounds.
        if exact_app_id is not None:
            bound = [app for app in explicit if app.app_id == exact_app_id]
            if len(bound) != 1:
                return Selection("no-match", "exact-app-not-recognized")
            explicit = bound
        if len(explicit) > 1:
            return Selection(
                "clarify", "multiple-apps", choices=tuple(app.label for app in explicit[:_MAX_CHOICES])
            )
        if explicit:
            app = explicit[0]
        elif context.preferred_app in self._apps:
            app = self._apps[context.preferred_app]
        else:
            return Selection("no-match", "no-app-selected")
        operations = [operation for operation in self.operations if operation.app_id == app.app_id]
        matches = [
            operation
            for operation in operations
            if any(_contains(words, alias) for alias in operation.aliases)
        ]
        if not matches:
            if not explicit:
                return Selection("no-match", "no-operation-selected")
            return Selection(
                "clarify",
                "operation-needed",
                app.app_id,
                choices=tuple(operation.name for operation in operations[:_MAX_CHOICES]),
            )
        if len(matches) > 1:
            return Selection(
                "clarify",
                "multiple-operations",
                app.app_id,
                choices=tuple(operation.name for operation in matches[:_MAX_CHOICES]),
            )
        operation = matches[0]
        # Detect explicit account mentions before filtering availability: never
        # silently substitute a working account for the disconnected one named.
        accounts = self._accounts(app, context)
        named = [
            account
            for account in accounts
            if any(_contains(words, alias) for alias in (*account.aliases, account.label))
        ]
        if len(named) > 1:
            return Selection(
                "clarify",
                "multiple-accounts",
                app.app_id,
                choices=tuple(sorted(account.label for account in named)[:_MAX_CHOICES]),
            )
        if named:
            accounts = named
        elif context.preferred_app == app.app_id and context.preferred_account is not None:
            accounts = [account for account in accounts if account.account_ref == context.preferred_account]
        if not self._implemented(operation):
            return Selection("unavailable", "operation-not-implemented", app.app_id)
        if operation.name not in context.allowed_operations:
            return Selection("unavailable", "operation-outside-context", app.app_id)
        if len(accounts) > 1:
            return Selection(
                "clarify",
                "account-needed",
                app.app_id,
                choices=tuple(sorted(account.label for account in accounts)[:_MAX_CHOICES]),
            )
        eligible = [account for account in accounts if self._eligible(operation, account, context)]
        if not eligible:
            return Selection("unavailable", "account-access-unavailable", app.app_id)
        return Selection(
            "selected",
            "exact-contract",
            app.app_id,
            eligible[0].account_ref,
            operation,
            connection_revision=eligible[0].revision,
        )


GMAIL = AppContract("gmail", "google", "Gmail", ("gmail", "email", "emails", "inbox"))
CALENDAR = AppContract("calendar", "google", "Google Calendar", ("calendar", "schedule", "am i free"))
CANVAS = AppContract("canvas", "canvas", "Canvas LMS", ("canvas", "canvas lms"))

_EVENT_RECEIPT = ReceiptContract(
    (
        "calendar_id",
        "event_id",
        "etag",
        "summary",
        "start",
        "end",
        "attendees",
        "status",
        "invitation_delivery",
    ),
    "Read back exact event fields and ETag; invitation delivery remains unknown.",
    True,
)
_MAIL_RECEIPT = ReceiptContract(
    ("to", "subject", "thread_id", "message_id", "status", "recipient_delivery"),
    "Verify exact recipient, subject and message in Sent mailbox; recipient delivery remains unknown.",
    True,
)
_GOOGLE_CONTRACTS = {
    "gmail.search": (
        GMAIL,
        ("search", "find", "look for", "check inbox", "check my inbox"),
        ReceiptContract(
            ("messages", "complete", "query", "untrusted_content", "bodies_retrieved"),
            "Verify bounded search headers, exact query and completeness; retrieved content remains untrusted.",
        ),
    ),
    "gmail.read": (
        GMAIL,
        ("read", "open", "show message"),
        ReceiptContract(
            ("message", "untrusted_content", "coverage", "attachments_retrieved"),
            "Read one exact message and report content coverage; content remains untrusted.",
            True,
        ),
    ),
    "gmail.send": (GMAIL, ("send", "compose", "draft", "write"), _MAIL_RECEIPT),
    "gmail.reply": (GMAIL, ("reply", "respond"), _MAIL_RECEIPT),
    "calendar.availability": (
        CALENDAR,
        ("am i free", "available", "availability", "free time", "busy"),
        ReceiptContract(
            ("calendars", "time_min", "time_max", "provider_window", "coverage"),
            "Verify selected calendars, exact requested and provider windows, and busy intervals.",
        ),
    ),
    "calendar.list": (
        CALENDAR,
        ("list", "upcoming", "what is on", "what's on"),
        ReceiptContract(
            ("events", "complete", "coverage", "untrusted_content", "calendar_timezone"),
            "Verify bounded owned-calendar page and completeness; event text remains untrusted.",
            True,
        ),
    ),
    "calendar.create": (CALENDAR, ("create", "schedule", "book", "add"), _EVENT_RECEIPT),
    "calendar.update": (CALENDAR, ("update", "move", "reschedule", "change"), _EVENT_RECEIPT),
}
_GOOGLE_OPERATIONS = tuple(
    OperationContract.from_capability(name, app, CAPABILITIES[name], receipt, aliases)
    for name, (app, aliases, receipt) in _GOOGLE_CONTRACTS.items()
)
CANVAS_COURSES = OperationContract.from_capability(
    "canvas.courses.list",
    CANVAS,
    CANVAS_CAPABILITIES["canvas.courses.list"],
    ReceiptContract(
        (
            "items",
            "pages",
            "coverage_complete",
            "count",
            "collection",
            "institution",
            "canvas_user_id",
            "account_id",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
        ),
        "Bind institution/account/consent and bounded enrolled courses to retrieval time; report pagination, coverage and untrusted content. Not wired into owner pilot.",
    ),
    ("courses", "classes", "enrollments"),
    implementation="candidate",
)
CANVAS_ASSIGNMENTS = OperationContract.from_capability(
    "canvas.assignments.list",
    CANVAS,
    CANVAS_CAPABILITIES["canvas.assignments.list"],
    ReceiptContract(
        (
            *CANVAS_COURSES.receipt.data_fields,
            "course",
            "course_enrollment_pages",
            "course_enrollment_coverage_complete",
            "date_authority",
        ),
        "Verify exact enrolled course/account and bounded assignments; preserve reported due-date authority and coverage; do not claim grades or submissions. Not wired into owner pilot.",
    ),
    ("assignments", "homework", "due dates"),
    implementation="candidate",
)


def default_catalog(
    *,
    canvas_enabled=False,
    workspace_enabled=False,
    include_workspace=False,
    github_enabled=False,
    include_github=False,
    notion_enabled=False,
    include_notion=False,
    microsoft_todo_enabled=False,
    include_microsoft_todo=False,
    slack_enabled=False,
    include_slack=False,
    sheets_enabled=False,
    include_sheets=False,
    contacts_enabled=False,
    include_contacts=False,
    tasks_enabled=False,
    include_tasks=False,
    outlook_mail_enabled=False,
    include_outlook_mail=False,
    discord_enabled=False,
    include_discord=False,
    dropbox_enabled=False,
    include_dropbox=False,
    slides_enabled=False,
    include_slides=False,
    outlook_calendar_enabled=False,
    include_outlook_calendar=False,
    linear_enabled=False,
    include_linear=False,
    asana_enabled=False,
    include_asana=False,
    onedrive_enabled=False,
    include_onedrive=False,
    classroom_enabled=False,
    include_classroom=False,
    onenote_enabled=False,
    include_onenote=False,
    trello_enabled=False,
    include_trello=False,
    gitlab_enabled=False,
    include_gitlab=False,
    forms_enabled=False,
    include_forms=False,
    chat_enabled=False,
    include_chat=False,
    outlook_contacts_enabled=False,
    include_outlook_contacts=False,
    microsoft_teams_enabled=False,
    include_microsoft_teams=False,
    airtable_enabled=False,
    include_airtable=False,
    todoist_enabled=False,
    include_todoist=False,
    figma_enabled=False,
    include_figma=False,
    zoom_enabled=False,
    include_zoom=False,
    hubspot_enabled=False,
    include_hubspot=False,
    jira_enabled=False,
    include_jira=False,
    calendly_enabled=False,
    include_calendly=False,
    miro_enabled=False,
    include_miro=False,
    monday_enabled=False,
    include_monday=False,
    box_enabled=False,
    include_box=False,
    mastodon_enabled=False,
    include_mastodon=False,
    vimeo_enabled=False,
    include_vimeo=False,
    smartsheet_enabled=False,
    include_smartsheet=False,
    zotero_enabled=False,
    include_zotero=False,
    wrike_enabled=False,
    include_wrike=False,
    microsoft_lists_enabled=False,
    include_microsoft_lists=False,
    sentry_enabled=False,
    include_sentry=False,
    shifts_enabled=False,
    include_shifts=False,
    planner_enabled=False,
    include_planner=False,
    youtube_enabled=False,
    include_youtube=False,
    search_console_enabled=False,
    include_search_console=False,
    analytics_enabled=False,
    include_analytics=False,
    confluence_enabled=False,
    include_confluence=False,
):
    """Only a configured pilot executor can promote the candidate contracts."""
    from dataclasses import replace

    canvas = (CANVAS_COURSES, CANVAS_ASSIGNMENTS)
    if canvas_enabled is True:
        canvas = tuple(replace(operation, implementation="pilot") for operation in canvas)
    apps: tuple[AppContract, ...] = (GMAIL, CALENDAR, CANVAS)
    operations: tuple[OperationContract, ...] = (*_GOOGLE_OPERATIONS, *canvas)
    if workspace_enabled is True or include_workspace is True:
        from .google_workspace_provider import CAPABILITIES as WORKSPACE_CAPABILITIES

        drive = AppContract("drive", "google-workspace", "Google Drive", ("drive", "google drive"))
        docs = AppContract("docs", "google-workspace", "Google Docs", ("docs", "google docs"))
        common = (
            "account_id",
            "google_subject",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "grant_namespace",
            "untrusted_content",
            "coverage",
            "source",
        )
        contracts = (
            (
                "drive.search",
                drive,
                ("search", "find", "list", "name prefix"),
                (
                    *common,
                    "items",
                    "pages",
                    "count",
                    "coverage_complete",
                    "provider_incomplete_search",
                    "next_page_available",
                    "name_prefix",
                    "content_retrieved",
                ),
            ),
            (
                "drive.metadata.get",
                drive,
                ("metadata", "file details", "file id"),
                (*common, "file", "response", "content_retrieved"),
            ),
            (
                "docs.read",
                docs,
                ("read", "open", "show text", "document id", "doc id"),
                (
                    *common,
                    "document_id",
                    "title",
                    "body_text",
                    "text_truncated",
                    "whole_document_retrieved",
                    "suggestions_view",
                    "response",
                ),
            ),
        )
        apps = (*apps, drive, docs)
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    app,
                    WORKSPACE_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify independently admitted Workspace grant and provider identity before/after bounded data read; metadata/text coverage remains explicit and content untrusted.",
                        name != "drive.search",
                    ),
                    aliases,
                    implementation="pilot" if workspace_enabled is True else "candidate",
                )
                for name, app, aliases, fields in contracts
            ),
        )
    if github_enabled is True or include_github is True:
        from .github_provider import CAPABILITIES as GITHUB_CAPABILITIES

        github = AppContract("github", "github", "GitHub", ("github", "git hub"))
        github_common = (
            "account_id",
            "github_subject",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "repository",
            "repository_id",
            "response",
            "source",
            "untrusted_content",
        )
        item = (
            *github_common,
            "number",
            "item_id",
            "state",
            "title",
            "body",
            "updated_at",
            "repository_before",
            "repository_after",
        )
        github_contracts = (
            (
                "github.repository.get",
                (
                    "repository metadata",
                    "repo metadata",
                    "repository details",
                    "repo details",
                    "repository information",
                    "repo information",
                ),
                (*github_common, "private", "archived", "default_branch", "description"),
            ),
            ("github.issue.get", ("issue",), item),
            ("github.pull.get", ("pull request", "pr"), (*item, "base_ref", "draft", "merged", "merged_at")),
        )
        apps = (*apps, github)
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    github,
                    GITHUB_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted repository ID, GitHub identity, item number and read-only GET coverage; raw provider text remains untrusted activity data.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if github_enabled is True else "candidate",
                )
                for name, aliases, fields in github_contracts
            ),
        )
    if notion_enabled is True or include_notion is True:
        from .notion_provider import CAPABILITIES as NOTION_CAPABILITIES, PAGE_READ

        notion = AppContract("notion", "notion", "Notion", ("notion",))
        apps = (*apps, notion)
        operations = (
            *operations,
            OperationContract.from_capability(
                PAGE_READ,
                notion,
                NOTION_CAPABILITIES[PAGE_READ],
                ReceiptContract(
                    (
                        "account_id",
                        "notion_subject",
                        "workspace_id",
                        "page_id",
                        "grant_namespace",
                        "connection_revision",
                        "admission_epoch",
                        "account_epoch",
                        "task_epoch",
                        "untrusted_content",
                        "source",
                        "blocks",
                        "coverage",
                        "pagination_complete",
                        "snapshot_atomic",
                        "page_last_edited_time",
                        "identity_before",
                        "identity_after",
                        "page_before",
                        "page_after",
                        "responses",
                    ),
                    "Verify the exact admitted page UUID, bot and workspace, completed bounded direct-child traversal and explicit coverage. No nested content; raw text is untrusted activity data.",
                    True,
                ),
                ("read page", "page id", "page text", "read", "show text"),
                implementation="pilot" if notion_enabled is True else "candidate",
            ),
        )
    if microsoft_todo_enabled is True or include_microsoft_todo is True:
        from .microsoft_todo_provider import CAPABILITIES as TODO_CAPABILITIES, LISTS_LIST, TASKS_LIST

        todo = AppContract(
            "microsoft",
            "microsoft-todo",
            "Microsoft To Do",
            ("microsoft to do", "microsoft todo", "ms to do", "ms todo"),
        )
        apps = (*apps, todo)
        todo_common = (
            "account_id",
            "microsoft_subject",
            "microsoft_tenant_id",
            "tenant_verification",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "untrusted_content",
            "source",
            "complete",
            "partial_reason",
            "coverage",
        )
        todo_contracts = (
            (
                LISTS_LIST,
                ("task lists", "list lists", "lists", "list names"),
                (*todo_common, "lists", "admitted_count", "unavailable_ids", "responses"),
                False,
            ),
            (
                TASKS_LIST,
                ("tasks", "task list id", "task list named", "list id", "list named"),
                (
                    *todo_common,
                    "list",
                    "list_id",
                    "selector_type",
                    "selector",
                    "max_results",
                    "tasks",
                    "pages",
                    "list_before",
                    "list_after",
                ),
                True,
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    todo,
                    TODO_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted list IDs, authenticated tenant and subject, and explicit task coverage; raw titles are untrusted activity data.",
                        exact_id,
                    ),
                    aliases,
                    implementation="pilot" if microsoft_todo_enabled is True else "candidate",
                )
                for name, aliases, fields, exact_id in todo_contracts
            ),
        )
    if slack_enabled is True or include_slack is True:
        from .slack_provider import CAPABILITIES as SLACK_CAPABILITIES, CHANNEL_GET, MESSAGES_RECENT

        slack = AppContract("slack", "slack", "Slack", ("slack",))
        apps = (*apps, slack)
        slack_common = (
            "account_id",
            "slack_subject",
            "team_id",
            "bot_id",
            "channel_id",
            "channel",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "untrusted_content",
            "source",
            "identity_before",
            "identity_after",
            "channel_before",
        )
        slack_contracts = (
            (
                CHANNEL_GET,
                ("metadata", "channel details", "channel information", "channel info"),
                slack_common,
            ),
            (
                MESSAGES_RECENT,
                ("message", "messages", "history"),
                (*slack_common, "messages", "coverage", "max_results", "response", "channel_after"),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    slack,
                    SLACK_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted same-workspace public channel, authenticated bot and member identity, and bounded one-page coverage; source text is untrusted activity data.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if slack_enabled is True else "candidate",
                )
                for name, aliases, fields in slack_contracts
            ),
        )
    if sheets_enabled is True or include_sheets is True:
        from .google_sheets_provider import CAPABILITIES as SHEETS_CAPABILITIES, METADATA, RANGE_READ

        sheets = AppContract("sheets", "google-sheets", "Google Sheets", ("google sheets", "sheets"))
        apps = (*apps, sheets)
        common = (
            "account_id",
            "google_subject",
            "spreadsheet_id",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "untrusted_content",
            "source",
            "responses",
        )
        contracts = (
            (
                METADATA,
                ("metadata", "tab metadata", "tab details"),
                (*common, "title", "sheets", "total_sheets", "omitted_sheets", "content_retrieved"),
            ),
            (
                RANGE_READ,
                ("range", "cell values", "entered values", "cells"),
                (
                    *common,
                    "sheet_id",
                    "sheet_title",
                    "range",
                    "requested_cells",
                    "entered_cells",
                    "formula_cells",
                    "truncated_cells",
                    "cells",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    sheets,
                    SHEETS_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted file, literal selected range and stable tab metadata; user-entered formulas and text are inert Activity data, never calculated values.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if sheets_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if contacts_enabled is True or include_contacts is True:
        from .google_contacts_provider import CAPABILITIES as CONTACTS_CAPABILITIES, CONTACT_GET

        contacts = AppContract("people", "google-contacts", "Google Contacts", ("google contacts",))
        apps = (*apps, contacts)
        operations = (
            *operations,
            OperationContract.from_capability(
                CONTACT_GET,
                contacts,
                CONTACTS_CAPABILITIES[CONTACT_GET],
                ReceiptContract(
                    (
                        "account_id",
                        "google_subject",
                        "resource_name",
                        "contact_source_id",
                        "grant_namespace",
                        "connection_revision",
                        "admission_epoch",
                        "account_epoch",
                        "task_epoch",
                        "untrusted_content",
                        "contact",
                        "contact_verified",
                        "recipient_bound",
                        "recipient_authorized",
                        "auto_import",
                        "source",
                        "identity_before",
                        "contact_response",
                        "identity_after",
                    ),
                    "Verify exact admitted contact and source identity; all returned fields are inert Activity data, not recipient verification or authority.",
                    True,
                ),
                ("contact record", "resource", "read", "contact"),
                implementation="pilot" if contacts_enabled is True else "candidate",
            ),
        )
    if tasks_enabled is True or include_tasks is True:
        from .google_tasks_provider import CAPABILITIES as TASKS_CAPABILITIES, METADATA, TASKS_LIST

        tasks_app = AppContract("tasks", "google-tasks", "Google Tasks", ("google tasks",))
        apps = (*apps, tasks_app)
        common = (
            "account_id",
            "google_subject",
            "tasklist_id",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "untrusted_content",
            "source",
            "list",
            "identity_before",
            "identity_after",
            "list_before",
            "list_fields",
            "content_retrieved",
        )
        contracts = (
            (METADATA, ("metadata", "list details"), common),
            (
                TASKS_LIST,
                ("tasks from", "from list id", "from task list id", "from tasklist id"),
                (
                    *common,
                    "tasks",
                    "max_results",
                    "list_after",
                    "page_response",
                    "page_etag",
                    "task_fields",
                    "task_count",
                    "completed_count",
                    "coverage",
                    "complete",
                    "partial_reason",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    tasks_app,
                    TASKS_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted task list, authenticated identity, bounded first page and explicit visible coverage. Task text and date-only due fields are inert Activity, not local reminders or actions.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if tasks_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if outlook_mail_enabled is True or include_outlook_mail is True:
        from .outlook_mail_provider import CAPABILITIES as OUTLOOK_CAPABILITIES, FOLDER_GET, MESSAGES_LIST

        outlook_app = AppContract("outlook", "outlook-mail", "Outlook Mail", ("outlook mail",))
        apps = (*apps, outlook_app)
        common = (
            "folder_id",
            "account_id",
            "microsoft_subject",
            "microsoft_tenant_id",
            "tenant_verification",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "untrusted_content",
            "identity_before",
            "identity_after",
            "folder",
            "folder_before_response",
            "folder_fields",
            "message_metadata_retrieved",
            "bodies_retrieved",
            "attachments_retrieved",
            "recipient_lists_retrieved",
            "sender_identity_verified",
            "recipient_authorized",
            "auto_import",
        )
        contracts = (
            (FOLDER_GET, ("metadata for folder", "folder metadata", "folder counts"), common),
            (
                MESSAGES_LIST,
                ("messages from", "message metadata", "mail messages"),
                (
                    *common,
                    "messages",
                    "message_count",
                    "unread_count",
                    "coverage",
                    "complete",
                    "partial_reason",
                    "max_results",
                    "page_response",
                    "folder_after",
                    "folder_after_response",
                    "folder_counts_changed",
                    "message_fields",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    outlook_app,
                    OUTLOOK_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted Outlook folder, identity and bounded metadata coverage; no body, attachments, recipient authority, writes or imports.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if outlook_mail_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if discord_enabled is True or include_discord is True:
        from .discord_provider import CAPABILITIES as DISCORD_CAPABILITIES, CHANNEL_GET, MESSAGES_LIST

        discord_app = AppContract("discord", "discord", "Discord", ("discord",))
        apps = (*apps, discord_app)
        common = (
            "channel_id",
            "account_id",
            "discord_subject",
            "guild_id",
            "application_id",
            "owner_user_id",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "channel",
            "permission_observation",
            "proof_before",
            "proof_after",
            "untrusted_content",
            "source",
        )
        contracts = (
            (CHANNEL_GET, ("channel metadata", "metadata for channel"), common),
            (
                MESSAGES_LIST,
                ("messages from", "recent messages", "discord messages"),
                (*common, "messages", "coverage", "max_results", "proof_page"),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    discord_app,
                    DISCORD_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted guild/text channel, current human and bot identity, public-to-members read-only permission and bounded page coverage. Message text is inert; no author data, attachment, send, or training.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if discord_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if dropbox_enabled is True or include_dropbox is True:
        from .dropbox_provider import CAPABILITIES as DROPBOX_CAPABILITIES, METADATA_GET, FOLDER_LIST

        dropbox_app = AppContract("dropbox", "dropbox", "Dropbox", ("dropbox",))
        apps = (*apps, dropbox_app)
        common = (
            "item_id",
            "account_id",
            "dropbox_subject",
            "root",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "item",
            "identity_before",
            "identity_after",
            "metadata_before",
            "complete",
            "partial_reason",
            "untrusted_content",
            "source",
        )
        contracts = (
            (METADATA_GET, ("metadata", "item details"), common),
            (
                FOLDER_LIST,
                ("folder id", "folder contents", "items from", "entries from"),
                (*common, "entries", "coverage", "max_results", "page_response", "metadata_after"),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    dropbox_app,
                    DROPBOX_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted Dropbox item, account/root identity and bounded nonrecursive folder page coverage. Metadata only, no content/download, sharing, write or continued pages.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if dropbox_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if slides_enabled is True or include_slides is True:
        from .google_slides_provider import CAPABILITIES as SLIDES_CAPABILITIES, PRESENTATION_GET, PAGE_READ

        slides_app = AppContract("slides", "google-slides", "Google Slides", ("google slides",))
        apps = (*apps, slides_app)
        common = (
            "presentation_id",
            "presentation",
            "presentation_before",
            "identity_before",
            "identity_after",
            "metadata_fields",
            "comments_mode",
            "complete",
            "partial_reason",
            "account_id",
            "google_subject",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "untrusted_content",
            "source",
        )
        contracts = (
            (PRESENTATION_GET, ("metadata", "presentation details"), (*common, "slides", "coverage")),
            (
                PAGE_READ,
                ("slide text", "slides text", "page id", "slide id"),
                (
                    *common,
                    "page",
                    "page_id",
                    "membership",
                    "page_fields",
                    "page_response",
                    "presentation_after",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    slides_app,
                    SLIDES_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted presentation and page with Google identity and bounded direct shape text or ordered presentation metadata. Never full deck, notes, media, tables or writes.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if slides_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if outlook_calendar_enabled is True or include_outlook_calendar is True:
        from .outlook_calendar_provider import (
            CAPABILITIES as CALENDAR_CAPABILITIES,
            CALENDAR_GET,
            EVENTS_LIST,
        )

        app = AppContract("outlook-calendar", "outlook-calendar", "Outlook Calendar", ("outlook calendar",))
        apps = (*apps, app)
        common = (
            "calendar_id",
            "account_id",
            "microsoft_subject",
            "microsoft_tenant_id",
            "tenant_verification",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "untrusted_content",
            "identity_before",
            "identity_after",
            "calendar",
            "calendar_before_response",
            "calendar_fields",
            "event_metadata_retrieved",
            "bodies_retrieved",
            "attendees_retrieved",
            "joins_retrieved",
            "availability_verified",
            "recipient_authorized",
            "auto_import",
        )
        contracts = (
            (CALENDAR_GET, ("metadata for calendar", "calendar details", "calendar metadata"), common),
            (
                EVENTS_LIST,
                ("events from", "event metadata", "events", "from calendar id"),
                (
                    *common,
                    "events",
                    "event_count",
                    "coverage",
                    "complete",
                    "partial_reason",
                    "start_at",
                    "end_at",
                    "max_results",
                    "page_response",
                    "calendar_after",
                    "calendar_after_response",
                    "event_fields",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    app,
                    CALENDAR_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify identity, exact non-shared calendar and bounded first event metadata page in the reviewed offset window, explicit partial coverage without availability claim; no body, attendees, joins or writes.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if outlook_calendar_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if linear_enabled is True or include_linear is True:
        from .linear_provider import CAPABILITIES as LINEAR_CAPABILITIES, PROJECT_GET, ISSUES_LIST

        app = AppContract(
            "linear",
            "linear",
            "Linear",
            ("linear project", "linear issues", "linear metadata", "linear issue"),
        )
        apps = (*apps, app)
        common = (
            "project_id",
            "account_id",
            "linear_subject",
            "linear_organization_id",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "untrusted_content",
            "actor",
            "identity_before",
            "identity_after",
            "project",
            "project_before_response",
            "issue_metadata_retrieved",
            "descriptions_retrieved",
            "comments_retrieved",
            "assignees_retrieved",
            "links_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        contracts = (
            (PROJECT_GET, ("metadata for project", "project metadata"), common),
            (
                ISSUES_LIST,
                ("issues from project", "issue metadata", "issues from"),
                (
                    *common,
                    "issues",
                    "issue_count",
                    "coverage",
                    "complete",
                    "partial_reason",
                    "max_results",
                    "project_in_page",
                    "project_after",
                    "page_response",
                    "project_after_response",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    app,
                    LINEAR_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted project UUID and active user/workspace identity; bounded first issue metadata page, explicit partial coverage. No descriptions, comments, assignees, links or writes.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if linear_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if asana_enabled is True or include_asana is True:
        from .asana_provider import CAPABILITIES as ASANA_CAPABILITIES, PROJECT_GET, TASKS_LIST

        app = AppContract(
            "asana",
            "asana",
            "Asana",
            ("asana project", "asana tasks", "asana metadata", "asana task"),
        )
        apps = (*apps, app)
        common = (
            "project_id",
            "account_id",
            "asana_subject",
            "asana_workspace_id",
            "asana_client_id",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "untrusted_content",
            "token_before",
            "token_after",
            "identity_before",
            "identity_after",
            "project",
            "project_before_response",
            "task_metadata_retrieved",
            "descriptions_retrieved",
            "comments_retrieved",
            "assignees_retrieved",
            "links_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        contracts = (
            (PROJECT_GET, ("metadata for project", "project metadata"), common),
            (
                TASKS_LIST,
                ("tasks from project", "task metadata", "tasks from"),
                (
                    *common,
                    "tasks",
                    "task_count",
                    "coverage",
                    "complete",
                    "partial_reason",
                    "max_results",
                    "project_after",
                    "page_response",
                    "project_after_response",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    app,
                    ASANA_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted project GID and exact OAuth client/scopes/expiry and user/workspace identity; bounded first task metadata page, explicit partial coverage. No descriptions, comments, assignees, links or writes.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if asana_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if onedrive_enabled is True or include_onedrive is True:
        from .onedrive_provider import CAPABILITIES as ONEDRIVE_CAPABILITIES, ITEM_GET, FOLDER_LIST

        app = AppContract("onedrive", "onedrive", "OneDrive", ("one drive", "microsoft onedrive"))
        apps = (*apps, app)
        common = (
            "item_id",
            "drive_id",
            "account_id",
            "microsoft_subject",
            "microsoft_tenant_id",
            "tenant_verification",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "untrusted_content",
            "identity_before",
            "identity_after",
            "drive",
            "drive_before_response",
            "drive_after_response",
            "item",
            "item_before_response",
            "children_retrieved",
            "contents_retrieved",
            "remote_items_retrieved",
            "download_links_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        contracts = (
            (ITEM_GET, ("metadata for item", "item metadata", "file metadata"), common),
            (
                FOLDER_LIST,
                ("children from", "items from", "folder contents", "folder page"),
                (
                    *common,
                    "items",
                    "item_count",
                    "coverage",
                    "complete",
                    "partial_reason",
                    "max_results",
                    "item_after",
                    "page_response",
                    "item_after_response",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    app,
                    ONEDRIVE_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact previously existing owned drive, user/tenant and admitted item or one bounded immediate folder metadata page; no contents, remote items, links, provisioning or writes.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if onedrive_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if classroom_enabled is True or include_classroom is True:
        from .google_classroom_provider import (
            CAPABILITIES as CLASSROOM_CAPABILITIES,
            COURSE_GET,
            COURSEWORK_LIST,
        )

        app = AppContract("classroom", "google-classroom", "Google Classroom", ("google classroom",))
        apps = (*apps, app)
        common = (
            "course_id",
            "account_id",
            "google_subject",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "untrusted_content",
            "source",
            "metadata_retention",
            "identity_before",
            "identity_after",
            "enrollment_before",
            "enrollment_after",
            "course",
            "course_before_response",
            "coursework_retrieved",
            "grades_retrieved",
            "submissions_retrieved",
            "roster_retrieved",
            "descriptions_retrieved",
            "materials_retrieved",
            "answers_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        contracts = (
            (COURSE_GET, ("metadata for course", "course metadata"), common),
            (
                COURSEWORK_LIST,
                ("coursework from course", "coursework metadata", "coursework from"),
                (
                    *common,
                    "coursework",
                    "coursework_count",
                    "coverage",
                    "complete",
                    "partial_reason",
                    "max_results",
                    "course_after",
                    "course_after_response",
                    "page_response",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    app,
                    CLASSROOM_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Validate exact current student enrollment and bounded active course/published coursework evidence in memory only; local explicitly reviewed transient display, generic audit, no grades, submissions, roster, content retention or writes.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if classroom_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if onenote_enabled is True or include_onenote is True:
        from .microsoft_onenote_provider import (
            CAPABILITIES as ONENOTE_CAPABILITIES,
            NOTEBOOK_GET,
            SECTION_GET,
            PAGES_LIST,
        )

        app = AppContract(
            "onenote", "microsoft-onenote", "Microsoft OneNote", ("onenote", "microsoft onenote")
        )
        apps = (*apps, app)
        common = (
            "notebook_id",
            "notebook",
            "notebook_before_response",
            "notebook_after_response",
            "pages_retrieved",
            "account_id",
            "microsoft_subject",
            "microsoft_tenant_id",
            "tenant_verification",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "untrusted_content",
            "metadata_retention",
            "identity_before",
            "identity_after",
            "content_retrieved",
            "previews_retrieved",
            "links_retrieved",
            "resources_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        section = (*common, "section_id", "section", "section_before_response", "section_after_response")
        contracts = (
            (NOTEBOOK_GET, ("notebook metadata", "notebook metadata for notebook"), common),
            (SECTION_GET, ("section metadata", "section metadata for notebook"), section),
            (
                PAGES_LIST,
                ("pages from", "page metadata"),
                (
                    *section,
                    "page_metadata",
                    "page_count",
                    "coverage",
                    "complete",
                    "partial_reason",
                    "max_results",
                    "pages_response",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    app,
                    ONENOTE_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact independently admitted owned unshared notebook and section ancestry in memory; local transient-only metadata display, generic audit, no page contents or writes.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if onenote_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if trello_enabled is True or include_trello is True:
        from .trello_provider import CAPABILITIES as TRELLO_CAPABILITIES, BOARD_GET, CARD_GET

        app = AppContract("trello", "trello", "Trello", ("trello",))
        apps = (*apps, app)
        common = (
            "board_id",
            "workspace_id",
            "board",
            "board_before_response",
            "board_after_response",
            "card_retrieved",
            "account_id",
            "trello_subject",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "untrusted_content",
            "metadata_retention",
            "identity_before",
            "identity_after",
            "content_retrieved",
            "comments_retrieved",
            "links_retrieved",
            "attachments_retrieved",
            "members_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        contracts = (
            (BOARD_GET, ("board metadata",), common),
            (
                CARD_GET,
                ("card metadata",),
                (*common, "card", "card_id", "list_id", "card_before_response", "card_after_response"),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    app,
                    TRELLO_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact admitted non-enterprise workspace board and regular card/list metadata in memory; local transient display only, generic audit, no content or writes.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if trello_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if gitlab_enabled is True or include_gitlab is True:
        from .gitlab_provider import CAPABILITIES as GITLAB_CAPABILITIES, PROJECT_GET, ISSUES_LIST

        app = AppContract("gitlab", "gitlab", "GitLab", ("gitlab",))
        apps = (*apps, app)
        common = (
            "account_id",
            "gitlab_subject",
            "client_id",
            "project_id",
            "project_path",
            "project",
            "project_before_response",
            "project_after_response",
            "issues_retrieved",
            "token_before",
            "token_after",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "untrusted_content",
            "metadata_retention",
            "membership_verified",
            "minimum_access_level",
            "body_retrieved",
            "comments_retrieved",
            "links_retrieved",
            "repository_retrieved",
            "confidential_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        contracts = (
            (PROJECT_GET, ("project metadata",), common),
            (
                ISSUES_LIST,
                ("issues from", "issue metadata"),
                (
                    *common,
                    "issues",
                    "issue_count",
                    "coverage",
                    "complete",
                    "partial_reason",
                    "max_results",
                    "issues_response",
                ),
            ),
        )
        operations = (
            *operations,
            *(
                OperationContract.from_capability(
                    name,
                    app,
                    GITLAB_CAPABILITIES[name],
                    ReceiptContract(
                        fields,
                        "Verify exact current active regular member, independently admitted project and ordinary nonconfidential issue metadata in memory; local transient display, generic audit, no body/repository or writes.",
                        True,
                    ),
                    aliases,
                    implementation="pilot" if gitlab_enabled is True else "candidate",
                )
                for name, aliases, fields in contracts
            ),
        )
    if forms_enabled is True or include_forms is True:
        from .google_forms_provider import CAPABILITIES as FORMS_CAPABILITIES, FORM_GET

        app = AppContract("forms", "google-forms", "Google Forms", ("google forms",))
        apps = (*apps, app)
        fields = (
            "form_id",
            "form",
            "account_id",
            "google_subject",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "untrusted_content",
            "source",
            "metadata_retention",
            "identity_before",
            "identity_after",
            "form_before_response",
            "form_after_response",
            "ownership_verified",
            "questions_retrieved",
            "responses_retrieved",
            "answers_retrieved",
            "sharing_retrieved",
            "links_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        operations = (
            *operations,
            OperationContract.from_capability(
                FORM_GET,
                app,
                FORMS_CAPABILITIES[FORM_GET],
                ReceiptContract(
                    fields,
                    "Verify exact admitted form access and explicit publication metadata in memory; no ownership, responses, question content or write; one transient local display and generic audit.",
                    True,
                ),
                ("metadata for form", "form metadata"),
                implementation="pilot" if forms_enabled is True else "candidate",
            ),
        )
    if chat_enabled is True or include_chat is True:
        from .google_chat_provider import CAPABILITIES as CHAT_CAPABILITIES, SPACE_GET

        app = AppContract("chat", "google-chat", "Google Chat", ("google chat",))
        apps = (*apps, app)
        fields = (
            "space_id",
            "space",
            "account_id",
            "google_subject",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "untrusted_content",
            "source",
            "metadata_retention",
            "identity_before",
            "identity_after",
            "space_before_response",
            "space_after_response",
            "ownership_verified",
            "user_membership_verified",
            "messages_retrieved",
            "members_retrieved",
            "descriptions_retrieved",
            "pins_retrieved",
            "links_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        operations = (
            *operations,
            OperationContract.from_capability(
                SPACE_GET,
                app,
                CHAT_CAPABILITIES[SPACE_GET],
                ReceiptContract(
                    fields,
                    "Verify exact independently admitted managed named space access and metadata; no ownership or membership claim, messages, members, pins, or writes. One transient local display and generic audit.",
                    True,
                ),
                ("metadata for space", "space metadata"),
                implementation="pilot" if chat_enabled is True else "candidate",
            ),
        )
    if outlook_contacts_enabled is True or include_outlook_contacts is True:
        from .outlook_contacts_provider import CAPABILITIES as OUTLOOK_CONTACTS_CAPABILITIES, CONTACT_GET

        app = AppContract("outlook-contacts", "outlook-contacts", "Outlook Contacts", ("outlook contacts",))
        apps = (*apps, app)
        fields = (
            "contact_id",
            "contact",
            "contact_response",
            "contact_fields",
            "account_id",
            "microsoft_subject",
            "microsoft_tenant_id",
            "tenant_verification",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "untrusted_content",
            "identity_before",
            "identity_after",
            "metadata_retention",
            "email_addresses_retrieved",
            "phone_numbers_retrieved",
            "postal_addresses_retrieved",
            "notes_retrieved",
            "photos_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        operations = (
            *operations,
            OperationContract.from_capability(
                CONTACT_GET,
                app,
                OUTLOOK_CONTACTS_CAPABILITIES[CONTACT_GET],
                ReceiptContract(
                    fields,
                    "Verify exact admitted immutable owner contact and selected name, company and job metadata only; transient display, no destination or import authority.",
                    True,
                ),
                ("metadata for contact", "contact metadata", "metadata for contact id"),
                implementation="pilot" if outlook_contacts_enabled is True else "candidate",
            ),
        )
    if microsoft_teams_enabled is True or include_microsoft_teams is True:
        from .microsoft_teams_provider import CAPABILITIES as TEAMS_CAPABILITIES, CHANNEL_GET

        app = AppContract("microsoft-teams", "microsoft-teams", "Microsoft Teams", ("microsoft teams",))
        apps = (*apps, app)
        fields = (
            "team_id",
            "channel_id",
            "channel",
            "channel_response",
            "channel_fields",
            "account_id",
            "microsoft_subject",
            "microsoft_tenant_id",
            "tenant_verification",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "untrusted_content",
            "identity_before",
            "identity_after",
            "metadata_retention",
            "user_membership_verified",
            "messages_retrieved",
            "members_retrieved",
            "links_retrieved",
            "email_retrieved",
            "description_retrieved",
            "recipient_authorized",
            "auto_import",
        )
        operations = (
            *operations,
            OperationContract.from_capability(
                CHANNEL_GET,
                app,
                TEAMS_CAPABILITIES[CHANNEL_GET],
                ReceiptContract(
                    fields, "Exact reviewed standard channel metadata for transient display only.", True
                ),
                ("channel metadata", "channel metadata for team"),
                implementation="pilot" if microsoft_teams_enabled is True else "candidate",
            ),
        )
    if airtable_enabled is True or include_airtable is True:
        from .airtable_provider import CAPABILITIES as AIRTABLE_CAPABILITIES, RECORDS_LIST

        app = AppContract("airtable", "airtable", "Airtable", ("airtable",))
        apps = (*apps, app)
        fields = (
            "base_id",
            "table_id",
            "field_ids",
            "max_results",
            "page",
            "account_id",
            "airtable_subject",
            "grant_namespace",
            "connection_revision",
            "admission_epoch",
            "account_epoch",
            "task_epoch",
            "source",
            "metadata_retention",
            "untrusted_content",
            "identity_before",
            "identity_after",
            "page_response",
            "ownership_verified",
            "recipient_authorized",
            "auto_import",
        )
        operations = (
            *operations,
            OperationContract.from_capability(
                RECORDS_LIST,
                app,
                AIRTABLE_CAPABILITIES[RECORDS_LIST],
                ReceiptContract(
                    fields,
                    "Exact reviewed selected scalar fields in a bounded Airtable page; temporary display only.",
                    True,
                ),
                ("airtable records for base id", "airtable records"),
                implementation="pilot" if airtable_enabled is True else "candidate",
            ),
        )
    if todoist_enabled is True or include_todoist is True:
        from .todoist_provider import CAPABILITIES as TODOIST_CAPABILITIES, TASKS_LIST as TODOIST_TASKS_LIST

        app = AppContract("todoist", "todoist", "Todoist", ("todoist",))
        apps = (*apps, app)
        fields = (
            "project_id", "max_results", "project", "page", "account_id", "todoist_subject",
            "grant_namespace", "connection_revision", "admission_epoch", "account_epoch", "task_epoch",
            "source", "metadata_retention", "untrusted_content", "identity_before", "identity_after",
            "project_before", "project_after", "page_response", "ownership_verified", "recipient_authorized", "auto_import",
        )
        operations = (*operations, OperationContract.from_capability(
            TODOIST_TASKS_LIST, app, TODOIST_CAPABILITIES[TODOIST_TASKS_LIST],
            ReceiptContract(fields, "Exact admitted private project bounded active tasks; temporary display only.", True),
            ("active tasks for project id", "active tasks", "tasks"),
            implementation="pilot" if todoist_enabled is True else "candidate",
        ))
    if figma_enabled is True or include_figma is True:
        from .figma_provider import CAPABILITIES as FIGMA_CAPABILITIES, FILE_GET as FIGMA_FILE_GET

        app = AppContract("figma", "figma", "Figma", ("figma",))
        apps = (*apps, app)
        fields = (
            "file_key", "file", "account_id", "figma_subject", "grant_namespace", "connection_revision",
            "admission_epoch", "account_epoch", "task_epoch", "source", "metadata_retention", "untrusted_content",
            "identity_before", "identity_after", "file_response", "ownership_verified", "recipient_authorized", "auto_import",
        )
        operations = (*operations, OperationContract.from_capability(
            FIGMA_FILE_GET, app, FIGMA_CAPABILITIES[FIGMA_FILE_GET],
            ReceiptContract(fields, "Exact reviewed Figma Design file metadata; temporary display only.", True),
            ("metadata for file key", "file metadata", "metadata"),
            implementation="pilot" if figma_enabled is True else "candidate",
        ))
    if zoom_enabled is True or include_zoom is True:
        from .zoom_provider import CAPABILITIES as ZOOM_CAPABILITIES, MEETINGS_LIST as ZOOM_MEETINGS_LIST

        app = AppContract("zoom", "zoom", "Zoom", ("zoom",))
        apps = (*apps, app)
        fields = (
            "user_id", "max_results", "page", "account_id", "zoom_subject", "zoom_account_id",
            "grant_namespace", "connection_revision", "admission_epoch", "account_epoch", "task_epoch",
            "source", "metadata_retention", "untrusted_content", "identity_before", "identity_after",
            "page_response", "ownership_verified", "recipient_authorized", "auto_import",
        )
        operations = (*operations, OperationContract.from_capability(
            ZOOM_MEETINGS_LIST, app, ZOOM_CAPABILITIES[ZOOM_MEETINGS_LIST],
            ReceiptContract(fields, "Reviewed exact current Zoom user hosted-meeting metadata; temporary first page only.", True),
            ("upcoming hosted meetings for user id", "upcoming hosted meetings", "hosted meetings"),
            implementation="pilot" if zoom_enabled is True else "candidate",
        ))
    if hubspot_enabled is True or include_hubspot is True:
        from .hubspot_provider import CAPABILITIES as HUBSPOT_CAPABILITIES, COMPANY_GET

        app = AppContract("hubspot", "hubspot", "HubSpot", ("hubspot",))
        apps = (*apps, app)
        fields = (
            "company_id", "company", "account_id", "hubspot_subject", "portal_id", "app_id", "client_id",
            "grant_namespace", "connection_revision", "admission_epoch", "account_epoch", "task_epoch",
            "source", "metadata_retention", "untrusted_content", "identity_before", "identity_after",
            "company_response", "ownership_verified", "recipient_authorized", "auto_import",
        )
        operations = (*operations, OperationContract.from_capability(
            COMPANY_GET, app, HUBSPOT_CAPABILITIES[COMPANY_GET],
            ReceiptContract(fields, "Exact reviewed HubSpot company metadata; temporary display only.", True),
            ("metadata for company id", "company metadata", "company"),
            implementation="pilot" if hubspot_enabled is True else "candidate",
        ))
    if jira_enabled is True or include_jira is True:
        from .jira_provider import CAPABILITIES as JIRA_CAPABILITIES, ISSUE_GET

        app = AppContract("jira", "jira", "Jira", ("jira",))
        apps = (*apps, app)
        fields = (
            "issue_id", "issue", "account_id", "jira_subject", "cloud_id", "site_url",
            "grant_namespace", "connection_revision", "admission_epoch", "account_epoch", "task_epoch",
            "source", "metadata_retention", "untrusted_content", "resource_before", "resource_after",
            "identity_before", "identity_after", "issue_response", "ownership_verified", "recipient_authorized", "auto_import",
        )
        operations = (*operations, OperationContract.from_capability(
            ISSUE_GET, app, JIRA_CAPABILITIES[ISSUE_GET],
            ReceiptContract(fields, "Exact reviewed Jira Cloud issue metadata; temporary display only.", True),
            ("metadata for issue id", "issue metadata", "issue"),
            implementation="pilot" if jira_enabled is True else "candidate",
        ))
    if calendly_enabled is True or include_calendly is True:
        from .calendly_provider import CAPABILITIES as CALENDLY_CAPABILITIES, EVENT_TYPE_GET

        app = AppContract("calendly", "calendly", "Calendly", ("calendly",))
        apps = (*apps, app)
        fields = (
            "event_type_id", "event_type", "account_id", "calendly_subject", "organization_id", "client_id",
            "grant_namespace", "connection_revision", "admission_epoch", "account_epoch", "task_epoch",
            "source", "metadata_retention", "untrusted_content", "user_before", "user_after",
            "identity_before", "identity_after", "event_response", "ownership_verified", "recipient_authorized", "auto_import",
        )
        operations = (*operations, OperationContract.from_capability(
            EVENT_TYPE_GET, app, CALENDLY_CAPABILITIES[EVENT_TYPE_GET],
            ReceiptContract(fields, "Exact reviewed Calendly own solo event type metadata; temporary display only.", True),
            ("metadata for event type id", "event type metadata", "event type"),
            implementation="pilot" if calendly_enabled is True else "candidate",
        ))
    if miro_enabled is True or include_miro is True:
        from .miro_provider import CAPABILITIES as MIRO_CAPABILITIES, BOARD_GET

        app = AppContract("miro", "miro", "Miro", ("miro",))
        apps = (*apps, app)
        fields = (
            "board_id", "board", "account_id", "miro_subject", "team_id",
            "grant_namespace", "connection_revision", "admission_epoch", "account_epoch", "task_epoch",
            "source", "metadata_retention", "untrusted_content",
            "identity_before", "identity_after", "board_response", "ownership_verified", "recipient_authorized", "auto_import",
        )
        operations = (*operations, OperationContract.from_capability(
            BOARD_GET, app, MIRO_CAPABILITIES[BOARD_GET],
            ReceiptContract(fields, "Exact reviewed Miro own board metadata; temporary display only.", True),
            ("metadata for board id", "board metadata", "board"),
            implementation="pilot" if miro_enabled is True else "candidate",
        ))
    if monday_enabled is True or include_monday is True:
        from .monday_provider import CAPABILITIES as MONDAY_CAPABILITIES, BOARD_GET

        app = AppContract("monday", "monday", "monday.com", ("monday.com", "monday"))
        apps = (*apps, app)
        fields = (
            "board_id", "board", "account_id", "monday_subject", "monday_account_id",
            "grant_namespace", "connection_revision", "admission_epoch", "account_epoch", "task_epoch",
            "source", "metadata_retention", "untrusted_content",
            "identity_before", "identity_after", "board_response", "ownership_verified", "recipient_authorized", "auto_import",
        )
        operations = (*operations, OperationContract.from_capability(
            BOARD_GET, app, MONDAY_CAPABILITIES[BOARD_GET],
            ReceiptContract(fields, "Exact reviewed monday.com own active private board metadata; temporary display only.", True),
            ("metadata for board id", "board metadata", "board"),
            implementation="pilot" if monday_enabled is True else "candidate",
        ))
    if box_enabled is True or include_box is True:
        from .box_provider import CAPABILITIES as BOX_CAPABILITIES, FILE_GET as BOX_FILE_GET

        app = AppContract("box", "box", "Box", ("box",))
        apps = (*apps, app)
        fields = (
            "file_id", "file", "account_id", "box_subject", "enterprise_id",
            "grant_namespace", "connection_revision", "admission_epoch", "account_epoch", "task_epoch",
            "source", "metadata_retention", "untrusted_content",
            "identity_before", "identity_after", "file_response", "ownership_verified", "recipient_authorized", "auto_import",
        )
        operations = (*operations, OperationContract.from_capability(
            BOX_FILE_GET, app, BOX_CAPABILITIES[BOX_FILE_GET],
            ReceiptContract(fields, "Exact reviewed Box own active file metadata; temporary display only.", True),
            ("metadata for file id", "file metadata", "file"),
            implementation="pilot" if box_enabled is True else "candidate",
        ))
    if mastodon_enabled is True or include_mastodon is True:
        from .mastodon_provider import CAPABILITIES as MASTODON_CAPABILITIES, LIST_GET, _FIELDS
        app = AppContract("mastodon", "mastodon", "Mastodon", ("mastodon",))
        apps = (*apps, app)
        operations = (*operations, OperationContract.from_capability(
            LIST_GET, app, MASTODON_CAPABILITIES[LIST_GET],
            ReceiptContract((*sorted(_FIELDS), "task_epoch"), "Exact reviewed owned personal list settings only, no members or timeline; temporary display.", True),
            ("list metadata", "list settings"), implementation="pilot" if mastodon_enabled is True else "candidate",
        ))
    if vimeo_enabled is True or include_vimeo is True:
        from .vimeo_provider import CAPABILITIES as VIMEO_CAPABILITIES, VIDEO_GET, _FIELDS
        app = AppContract("vimeo", "vimeo", "Vimeo", ("vimeo",))
        apps = (*apps, app)
        operations = (*operations, OperationContract.from_capability(
            VIDEO_GET, app, VIMEO_CAPABILITIES[VIDEO_GET],
            ReceiptContract((*sorted(_FIELDS), "task_epoch"), "Exact reviewed owner standard video metadata/processing status only; no playback proof; temporary display.", True),
            ("video metadata", "video processing status"), implementation="pilot" if vimeo_enabled is True else "candidate",
        ))
    if smartsheet_enabled is True or include_smartsheet is True:
        from .smartsheet_provider import CAPABILITIES as SMARTSHEET_CAPABILITIES, CELL_GET, _FIELDS
        app = AppContract("smartsheet", "smartsheet", "Smartsheet", ("smartsheet",))
        apps = (*apps, app)
        operations = (*operations, OperationContract.from_capability(
            CELL_GET, app, SMARTSHEET_CAPABILITIES[CELL_GET],
            ReceiptContract((*sorted(_FIELDS), "task_epoch"), "Exact reviewed owner-selected single literal cell only; temporary display; no formula evaluation.", True),
            ("cell", "selected cell"), implementation="pilot" if smartsheet_enabled is True else "candidate",
        ))
    if zotero_enabled is True or include_zotero is True:
        from .zotero_provider import CAPABILITIES as ZOTERO_CAPABILITIES, ITEM_GET, _FIELDS
        app = AppContract("zotero", "zotero", "Zotero", ("zotero",))
        apps = (*apps, app)
        operations = (*operations, OperationContract.from_capability(
            ITEM_GET, app, ZOTERO_CAPABILITIES[ITEM_GET],
            ReceiptContract((*sorted(_FIELDS), "task_epoch"), "Exact reviewed personal library book/journal article metadata; no source authenticity proof; temporary display only.", True),
            ("bibliography item", "bibliography record"), implementation="pilot" if zotero_enabled is True else "candidate",
        ))
    if wrike_enabled is True or include_wrike is True:
        from .wrike_provider import CAPABILITIES as WRIKE_CAPABILITIES, SCHEDULE_GET, _FIELDS
        app = AppContract("wrike", "wrike", "Wrike", ("wrike",))
        apps = (*apps, app)
        operations = (*operations, OperationContract.from_capability(
            SCHEDULE_GET, app, WRIKE_CAPABILITIES[SCHEDULE_GET],
            ReceiptContract((*sorted(_FIELDS), "task_epoch"), "Exact reviewed current owner-assigned base work schedule only, not actual availability; temporary display only.", True),
            ("base work schedule", "assigned base schedule"), implementation="pilot" if wrike_enabled is True else "candidate",
        ))
    if microsoft_lists_enabled is True or include_microsoft_lists is True:
        from .microsoft_lists_provider import CAPABILITIES as LISTS_CAPABILITIES, LIST_GET, ITEM_GET, _FIELDS
        app = AppContract("microsoft-lists", "microsoft-lists", "Microsoft Lists", ("microsoft lists",))
        apps = (*apps, app)
        fields = (*sorted(_FIELDS), "task_epoch")
        for name, hints in ((LIST_GET, ("metadata for list id", "list metadata")), (ITEM_GET, ("item title", "selected item title"))):
            operations = (*operations, OperationContract.from_capability(
                name, app, LISTS_CAPABILITIES[name],
                ReceiptContract(fields, "Exact reviewed Microsoft Lists metadata or selected literal Title only; temporary display only.", True),
                hints, implementation="pilot" if microsoft_lists_enabled is True else "candidate",
            ))
    if sentry_enabled is True or include_sentry is True:
        from .sentry_provider import CAPABILITIES as SENTRY_CAPABILITIES, ORG_GET, ERROR_COUNT, _FIELDS
        app = AppContract("sentry", "sentry", "Sentry", ("sentry",))
        apps = (*apps, app)
        fields = (*sorted(_FIELDS), "task_epoch")
        for name, hints in ((ORG_GET, ("metadata for organization id", "organization metadata")), (ERROR_COUNT, ("accepted error count", "error count"))):
            operations = (*operations, OperationContract.from_capability(
                name, app, SENTRY_CAPABILITIES[name],
                ReceiptContract(fields, "Exact reviewed Sentry owner organization or accepted-error ingestion aggregate; temporary display only.", True),
                hints, implementation="pilot" if sentry_enabled is True else "candidate",
            ))
    if shifts_enabled is True or include_shifts is True:
        from .microsoft_shifts_provider import CAPABILITIES as SHIFTS_CAPABILITIES, SHIFT_GET, _FIELDS
        app = AppContract("shifts", "microsoft-shifts", "Microsoft Shifts", ("microsoft shifts", "teams shifts"))
        apps = (*apps, app)
        operations = (*operations, OperationContract.from_capability(
            SHIFT_GET, app, SHIFTS_CAPABILITIES[SHIFT_GET],
            ReceiptContract((*sorted(_FIELDS), "task_epoch"), "Exact reviewed self-assigned shared shift UTC start/end and last modified; temporary display only.", True),
            ("metadata for team id", "shift metadata", "shift times"), implementation="pilot" if shifts_enabled is True else "candidate",
        ))
    if planner_enabled is True or include_planner is True:
        from .microsoft_planner_provider import CAPABILITIES as PLANNER_CAPABILITIES, PLAN_GET, _FIELDS
        app = AppContract("planner", "microsoft-planner", "Microsoft Planner", ("microsoft planner", "planner"))
        apps = (*apps, app)
        fields = (*sorted(_FIELDS), "task_epoch")
        operations = (*operations, OperationContract.from_capability(
            PLAN_GET, app, PLANNER_CAPABILITIES[PLAN_GET],
            ReceiptContract(fields, "Exact reviewed self-created group Planner plan metadata; temporary display only.", True),
            ("metadata for plan id", "plan metadata", "plan"), implementation="pilot" if planner_enabled is True else "candidate",
        ))
    if youtube_enabled is True or include_youtube is True:
        from .youtube_provider import CAPABILITIES as YOUTUBE_CAPABILITIES, VIDEO_GET, _FIELDS
        app = AppContract("youtube", "youtube", "YouTube", ("youtube",))
        apps = (*apps, app)
        fields = (*sorted(_FIELDS), "task_epoch")
        operations = (*operations, OperationContract.from_capability(
            VIDEO_GET, app, YOUTUBE_CAPABILITIES[VIDEO_GET],
            ReceiptContract(fields, "Exact separately reviewed own channel YouTube video metadata; temporary display only.", True),
            ("metadata for video id", "video metadata", "video"), implementation="pilot" if youtube_enabled is True else "candidate",
        ))
    if search_console_enabled is True or include_search_console is True:
        from .google_search_console_provider import CAPABILITIES as SEARCH_CAPABILITIES, PROPERTY_GET, PERFORMANCE_GET, _FIELDS
        app = AppContract("search-console", "google-search-console", "Google Search Console", ("google search console", "search console"))
        apps = (*apps, app)
        fields = (*sorted(_FIELDS), "task_epoch")
        for name, hints in ((PROPERTY_GET, ("search console metadata", "site property")), (PERFORMANCE_GET, ("web performance", "web search performance", "search console performance"))):
            operations = (*operations, OperationContract.from_capability(
                name, app, SEARCH_CAPABILITIES[name],
                ReceiptContract(fields, "Exact separately reviewed Search Console property or finalized aggregate; temporary display only, not complete traffic.", True),
                hints, implementation="pilot" if search_console_enabled is True else "candidate",
            ))
    if analytics_enabled is True or include_analytics is True:
        from .google_analytics_provider import CAPABILITIES as ANALYTICS_CAPABILITIES, PROPERTY_GET, ACTIVE_USERS, _FIELDS

        app = AppContract("analytics", "google-analytics", "Google Analytics", ("google analytics", "analytics"))
        apps = (*apps, app)
        fields = (*sorted(_FIELDS), "task_epoch")
        for name, hints in ((PROPERTY_GET, ("analytics metadata", "property metadata")), (ACTIVE_USERS, ("analytics active users", "active users"))):
            operations = (*operations, OperationContract.from_capability(
                name, app, ANALYTICS_CAPABILITIES[name],
                ReceiptContract(fields, "Exact separately reviewed Analytics property read; temporary display only.", True),
                hints, implementation="pilot" if analytics_enabled is True else "candidate",
            ))
    if confluence_enabled is True or include_confluence is True:
        from .confluence_provider import CAPABILITIES as CONFLUENCE_CAPABILITIES, PAGE_GET as CONFLUENCE_PAGE_GET

        app = AppContract("confluence", "confluence", "Confluence", ("confluence",))
        apps = (*apps, app)
        fields = (
            "page_id", "page", "account_id", "confluence_subject", "cloud_id", "site_url",
            "grant_namespace", "connection_revision", "admission_epoch", "account_epoch", "task_epoch",
            "source", "metadata_retention", "untrusted_content", "resource_before", "resource_after",
            "identity_before", "identity_after", "page_response", "ownership_verified", "recipient_authorized", "auto_import",
        )
        operations = (*operations, OperationContract.from_capability(
            CONFLUENCE_PAGE_GET, app, CONFLUENCE_CAPABILITIES[CONFLUENCE_PAGE_GET],
            ReceiptContract(fields, "Exact reviewed Confluence own current page metadata; temporary display only.", True),
            ("metadata for page id", "page metadata", "page"),
            implementation="pilot" if confluence_enabled is True else "candidate",
        ))
    return IntegrationCatalog(apps, operations)
