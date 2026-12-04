"""Closed host registry for independently admitted read providers.

No discovery, credentials, model-supplied provider identifiers or grants live in
this module. A provider must have an explicit operation contract and adapter.
"""

from dataclasses import dataclass
from importlib import import_module


@dataclass(frozen=True)
class ReadProvider:
    namespace: str
    provider: str
    runtime: str
    config_key: str
    adapter: str
    connector: str
    connection_module: str
    connection_class: str
    operations: frozenset[str]
    apps: tuple[tuple[str, str], ...]
    account_label: str
    account_aliases: tuple[str, ...]
    error_prefix: str
    subject_key: str
    sources: tuple[str, ...]
    source_prefixes: tuple[str, ...]
    plan_module: str | None = None
    connector_identity_fields: tuple[str, ...] = ("subject",)
    catalog_flag: str | None = None
    metadata_retention: str = "durable"

    def contract(self):
        return import_module("." + self.adapter, __package__)

    def connection_store(self):
        return getattr(import_module("." + self.connection_module, __package__), self.connection_class)

    def plan(self):
        return import_module("." + self.plan_module, __package__) if self.plan_module else None

    @property
    def catalog_enable_key(self):
        """Closed registry name, not model-selected provider discovery."""
        return (self.catalog_flag or self.runtime) + "_enabled"

    @property
    def label(self):
        return (
            self.apps[0][1]
            if len(self.apps) == 1
            else self.account_label.removeprefix("Connected ").removesuffix(" account")
        )


CANVAS = ReadProvider(
    "canvas",
    "canvas",
    "canvas",
    "canvas",
    "canvas_provider",
    "CanvasConnector",
    "canvas_connection",
    "CanvasConnectionStore",
    frozenset({"canvas.courses.list", "canvas.assignments.list"}),
    (("canvas", "Canvas LMS"),),
    "Connected Canvas account",
    ("school canvas account",),
    "canvas",
    "canvas_user_id",
    ("canvas",),
    ("canvas:%",),
)
WORKSPACE = ReadProvider(
    "google-workspace-read",
    "google-workspace",
    "workspace",
    "google_workspace",
    "google_workspace_provider",
    "GoogleWorkspaceConnector",
    "google_workspace_connection",
    "WorkspaceConnectionStore",
    frozenset({"drive.search", "drive.metadata.get", "docs.read"}),
    (("drive", "Google Drive"), ("docs", "Google Docs")),
    "Connected Workspace account",
    ("workspace account",),
    "workspace",
    "google_subject",
    ("google-workspace", "google-workspace-read"),
    ("drive:%", "docs:%", "google-workspace:%", "google-workspace-read:%"),
)
GITHUB = ReadProvider(
    "github-read",
    "github",
    "github",
    "github",
    "github_provider",
    "GitHubReadConnector",
    "github_connection",
    "GitHubConnectionStore",
    frozenset({"github.repository.get", "github.issue.get", "github.pull.get"}),
    (("github", "GitHub"),),
    "Connected GitHub account",
    ("github account",),
    "github",
    "github_subject",
    ("github", "github-read"),
    ("github:%", "github-read:%"),
    "github_plan",
)
NOTION = ReadProvider(
    "notion-read",
    "notion",
    "notion",
    "notion",
    "notion_provider",
    "NotionReadConnector",
    "notion_connection",
    "NotionConnectionStore",
    frozenset({"notion.page.read"}),
    (("notion", "Notion"),),
    "Connected Notion account",
    ("notion account",),
    "notion",
    "notion_subject",
    ("notion", "notion-read"),
    ("notion:%", "notion-read:%"),
    "notion_plan",
)
MICROSOFT_TODO = ReadProvider(
    "microsoft-todo-read",
    "microsoft-todo",
    "microsoft_todo",
    "microsoft_todo",
    "microsoft_todo_provider",
    "MicrosoftTodoConnector",
    "microsoft_todo_connection",
    "MicrosoftTodoConnectionStore",
    frozenset({"microsoft.todo.lists.list", "microsoft.todo.tasks.list"}),
    (("microsoft", "Microsoft To Do"),),
    "Connected Microsoft To Do account",
    ("microsoft todo account", "microsoft to do account"),
    "microsoft-todo",
    "microsoft_subject",
    ("microsoft", "microsoft-todo", "microsoft-todo-read"),
    ("microsoft:%", "microsoft-todo:%", "microsoft-todo-read:%"),
    "microsoft_todo_plan",
    ("subject", "tenant_id"),
)
SLACK = ReadProvider(
    "slack-read",
    "slack",
    "slack",
    "slack",
    "slack_provider",
    "SlackReadConnector",
    "slack_connection",
    "SlackConnectionStore",
    frozenset({"slack.channel.get", "slack.messages.recent"}),
    (("slack", "Slack"),),
    "Connected Slack account",
    ("slack account",),
    "slack",
    "slack_subject",
    ("slack", "slack-read"),
    ("slack:%", "slack-read:%"),
    "slack_plan",
    ("subject", "team_id", "bot_id"),
)
SHEETS = ReadProvider(
    "google-sheets-read",
    "google-sheets",
    "google_sheets",
    "google_sheets",
    "google_sheets_provider",
    "GoogleSheetsConnector",
    "google_sheets_connection",
    "SheetsConnectionStore",
    frozenset({"sheets.metadata.get", "sheets.range.read"}),
    (("sheets", "Google Sheets"),),
    "Connected Google Sheets account",
    ("sheets account",),
    "sheets",
    "google_subject",
    ("sheets", "google-sheets", "google-sheets-read"),
    ("sheets:%", "google-sheets:%", "google-sheets-read:%"),
    "google_sheets_plan",
    catalog_flag="sheets",
)
CONTACTS = ReadProvider(
    "google-contacts-read",
    "google-contacts",
    "google_contacts",
    "google_contacts",
    "google_contacts_provider",
    "GoogleContactsConnector",
    "google_contacts_connection",
    "GoogleContactsConnectionStore",
    frozenset({"people.contact.get"}),
    (("people", "Google Contacts"),),
    "Connected Google Contacts account",
    ("google contacts account",),
    "contacts",
    "google_subject",
    ("people", "google-contacts", "google-contacts-read"),
    ("people:%", "google-contacts:%", "google-contacts-read:%"),
    "google_contacts_plan",
    catalog_flag="contacts",
)
TASKS = ReadProvider(
    "google-tasks-read",
    "google-tasks",
    "google_tasks",
    "google_tasks",
    "google_tasks_provider",
    "GoogleTasksConnector",
    "google_tasks_connection",
    "GoogleTasksConnectionStore",
    frozenset({"tasks.tasklist.get", "tasks.tasks.list"}),
    (("tasks", "Google Tasks"),),
    "Connected Google Tasks account",
    ("google tasks account",),
    "tasks",
    "google_subject",
    ("google-tasks", "google-tasks-read"),
    ("google-tasks:%", "google-tasks-read:%"),
    "google_tasks_plan",
    catalog_flag="tasks",
)
OUTLOOK_MAIL = ReadProvider(
    "outlook-mail-read",
    "outlook-mail",
    "outlook_mail",
    "outlook_mail",
    "outlook_mail_provider",
    "OutlookMailConnector",
    "outlook_mail_connection",
    "OutlookMailConnectionStore",
    frozenset({"outlook.folder.get", "outlook.messages.list"}),
    (("outlook", "Outlook Mail"),),
    "Connected Outlook Mail account",
    ("outlook mail account",),
    "outlook",
    "microsoft_subject",
    ("outlook", "outlook-mail", "outlook-mail-read"),
    ("outlook:%", "outlook-mail:%", "outlook-mail-read:%"),
    "outlook_mail_plan",
    ("subject", "tenant_id"),
)
DISCORD = ReadProvider(
    "discord-read",
    "discord",
    "discord",
    "discord",
    "discord_provider",
    "DiscordReadConnector",
    "discord_connection",
    "DiscordConnectionStore",
    frozenset({"discord.channel.get", "discord.messages.list"}),
    (("discord", "Discord"),),
    "Connected Discord bot account",
    ("discord account", "discord bot account"),
    "discord",
    "discord_subject",
    ("discord", "discord-read"),
    ("discord:%", "discord-read:%"),
    "discord_plan",
    ("subject", "guild_id", "application_id", "owner_user_id"),
)
DROPBOX = ReadProvider(
    "dropbox-read",
    "dropbox",
    "dropbox",
    "dropbox",
    "dropbox_provider",
    "DropboxReadConnector",
    "dropbox_connection",
    "DropboxConnectionStore",
    frozenset({"dropbox.metadata.get", "dropbox.folder.list"}),
    (("dropbox", "Dropbox"),),
    "Connected Dropbox account",
    ("dropbox account",),
    "dropbox",
    "dropbox_subject",
    ("dropbox", "dropbox-read"),
    ("dropbox:%", "dropbox-read:%"),
    "dropbox_plan",
    ("subject", "root"),
)
SLIDES = ReadProvider(
    "google-slides-read",
    "google-slides",
    "google_slides",
    "google_slides",
    "google_slides_provider",
    "GoogleSlidesConnector",
    "google_slides_connection",
    "GoogleSlidesConnectionStore",
    frozenset({"slides.presentation.get", "slides.page.read"}),
    (("slides", "Google Slides"),),
    "Connected Google Slides account",
    ("google slides account",),
    "slides",
    "google_subject",
    ("slides", "google-slides", "google-slides-read"),
    ("slides:%", "google-slides:%", "google-slides-read:%"),
    "google_slides_plan",
    catalog_flag="slides",
)
OUTLOOK_CALENDAR = ReadProvider(
    "outlook-calendar-read",
    "outlook-calendar",
    "outlook_calendar",
    "outlook_calendar",
    "outlook_calendar_provider",
    "OutlookCalendarConnector",
    "outlook_calendar_connection",
    "OutlookCalendarConnectionStore",
    frozenset({"outlook-calendar.calendar.get", "outlook-calendar.events.list"}),
    (("outlook-calendar", "Outlook Calendar"),),
    "Connected Outlook Calendar account",
    ("outlook calendar account",),
    "outlook-calendar",
    "microsoft_subject",
    ("outlook-calendar", "outlook-calendar-read"),
    ("outlook-calendar:%", "outlook-calendar-read:%"),
    "outlook_calendar_plan",
    ("subject", "tenant_id"),
)
LINEAR = ReadProvider(
    "linear-read",
    "linear",
    "linear",
    "linear",
    "linear_provider",
    "LinearReadConnector",
    "linear_connection",
    "LinearConnectionStore",
    frozenset({"linear.project.get", "linear.issues.list"}),
    (("linear", "Linear"),),
    "Connected Linear account",
    ("linear account",),
    "linear",
    "linear_subject",
    ("linear", "linear-read"),
    ("linear:%", "linear-read:%"),
    "linear_plan",
    ("subject", "organization_id"),
)
ASANA = ReadProvider(
    "asana-read",
    "asana",
    "asana",
    "asana",
    "asana_provider",
    "AsanaReadConnector",
    "asana_connection",
    "AsanaConnectionStore",
    frozenset({"asana.project.get", "asana.tasks.list"}),
    (("asana", "Asana"),),
    "Connected Asana account",
    ("asana account",),
    "asana",
    "asana_subject",
    ("asana", "asana-read"),
    ("asana:%", "asana-read:%"),
    "asana_plan",
    ("subject", "workspace_id", "client_id"),
)
ONEDRIVE = ReadProvider(
    "onedrive-read",
    "onedrive",
    "onedrive",
    "onedrive",
    "onedrive_provider",
    "OneDriveConnector",
    "onedrive_connection",
    "OneDriveConnectionStore",
    frozenset({"onedrive.item.get", "onedrive.folder.list"}),
    (("onedrive", "OneDrive"),),
    "Connected OneDrive account",
    ("onedrive account",),
    "onedrive",
    "microsoft_subject",
    ("onedrive", "onedrive-read"),
    ("onedrive:%", "onedrive-read:%"),
    "onedrive_plan",
    ("subject", "tenant_id", "drive_id"),
)
CLASSROOM = ReadProvider(
    "google-classroom-read",
    "google-classroom",
    "google_classroom",
    "google_classroom",
    "google_classroom_provider",
    "GoogleClassroomConnector",
    "google_classroom_connection",
    "GoogleClassroomConnectionStore",
    frozenset({"classroom.course.get", "classroom.coursework.list"}),
    (("classroom", "Google Classroom"),),
    "Connected Google Classroom account",
    ("google classroom account",),
    "classroom",
    "google_subject",
    ("classroom", "google-classroom", "google-classroom-read"),
    ("classroom:%", "google-classroom:%", "google-classroom-read:%"),
    "google_classroom_plan",
    catalog_flag="classroom",
    metadata_retention="transient-only",
)
ONENOTE = ReadProvider(
    "microsoft-onenote-read",
    "microsoft-onenote",
    "microsoft_onenote",
    "microsoft_onenote",
    "microsoft_onenote_provider",
    "OneNoteConnector",
    "microsoft_onenote_connection",
    "OneNoteConnectionStore",
    frozenset({"onenote.notebook.get", "onenote.section.get", "onenote.pages.list"}),
    (("onenote", "Microsoft OneNote"),),
    "Connected Microsoft OneNote account",
    ("onenote account", "microsoft onenote account"),
    "onenote",
    "microsoft_subject",
    ("onenote", "microsoft-onenote", "microsoft-onenote-read"),
    ("onenote:%", "microsoft-onenote:%", "microsoft-onenote-read:%"),
    "microsoft_onenote_plan",
    ("subject", "tenant_id"),
    catalog_flag="onenote",
    metadata_retention="transient-only",
)
TRELLO = ReadProvider(
    "trello-read",
    "trello",
    "trello",
    "trello",
    "trello_provider",
    "TrelloConnector",
    "trello_connection",
    "TrelloConnectionStore",
    frozenset({"trello.board.get", "trello.card.get"}),
    (("trello", "Trello"),),
    "Connected Trello account",
    ("trello account",),
    "trello",
    "trello_subject",
    ("trello", "trello-read"),
    ("trello:%", "trello-read:%"),
    "trello_plan",
    ("subject", "workspace_id"),
    metadata_retention="transient-only",
)
GITLAB = ReadProvider(
    "gitlab-read",
    "gitlab",
    "gitlab",
    "gitlab",
    "gitlab_provider",
    "GitLabReadConnector",
    "gitlab_connection",
    "GitLabConnectionStore",
    frozenset({"gitlab.project.get", "gitlab.issues.list"}),
    (("gitlab", "GitLab"),),
    "Connected GitLab account",
    ("gitlab account",),
    "gitlab",
    "gitlab_subject",
    ("gitlab", "gitlab-read"),
    ("gitlab:%", "gitlab-read:%"),
    "gitlab_plan",
    ("subject", "client_id"),
    metadata_retention="transient-only",
)
FORMS = ReadProvider(
    "google-forms-read",
    "google-forms",
    "google_forms",
    "google_forms",
    "google_forms_provider",
    "GoogleFormsConnector",
    "google_forms_connection",
    "GoogleFormsConnectionStore",
    frozenset({"forms.form.get"}),
    (("forms", "Google Forms"),),
    "Connected Google Forms account",
    ("google forms account",),
    "forms",
    "google_subject",
    ("forms", "google-forms", "google-forms-read"),
    ("forms:%", "google-forms:%", "google-forms-read:%"),
    "google_forms_plan",
    catalog_flag="forms",
    metadata_retention="transient-only",
)
CHAT = ReadProvider(
    "google-chat-read",
    "google-chat",
    "google_chat",
    "google_chat",
    "google_chat_provider",
    "GoogleChatConnector",
    "google_chat_connection",
    "GoogleChatConnectionStore",
    frozenset({"chat.space.get"}),
    (("chat", "Google Chat"),),
    "Connected Google Chat account",
    ("google chat account",),
    "chat",
    "google_subject",
    ("chat", "google-chat", "google-chat-read"),
    ("chat:%", "google-chat:%", "google-chat-read:%"),
    "google_chat_plan",
    catalog_flag="chat",
    metadata_retention="transient-only",
)
OUTLOOK_CONTACTS = ReadProvider(
    "outlook-contacts-read",
    "outlook-contacts",
    "outlook_contacts",
    "outlook_contacts",
    "outlook_contacts_provider",
    "OutlookContactsConnector",
    "outlook_contacts_connection",
    "OutlookContactsConnectionStore",
    frozenset({"outlook-contacts.contact.get"}),
    (("outlook-contacts", "Outlook Contacts"),),
    "Connected Outlook Contacts account",
    ("outlook contacts account",),
    "outlook-contacts",
    "microsoft_subject",
    ("outlook-contacts", "outlook-contacts-read"),
    ("outlook-contacts:%", "outlook-contacts-read:%"),
    "outlook_contacts_plan",
    ("subject", "tenant_id"),
    metadata_retention="transient-only",
)
TEAMS = ReadProvider(
    "microsoft-teams-read",
    "microsoft-teams",
    "microsoft_teams",
    "microsoft_teams",
    "microsoft_teams_provider",
    "MicrosoftTeamsConnector",
    "microsoft_teams_connection",
    "MicrosoftTeamsConnectionStore",
    frozenset({"microsoft-teams.channel.get"}),
    (("microsoft-teams", "Microsoft Teams"),),
    "Connected Microsoft Teams account",
    ("microsoft teams account",),
    "microsoft-teams",
    "microsoft_subject",
    ("microsoft-teams", "microsoft-teams-read"),
    ("microsoft-teams:%", "microsoft-teams-read:%"),
    "microsoft_teams_plan",
    ("subject", "tenant_id"),
    metadata_retention="transient-only",
)
AIRTABLE = ReadProvider(
    "airtable-read",
    "airtable",
    "airtable",
    "airtable",
    "airtable_provider",
    "AirtableConnector",
    "airtable_connection",
    "AirtableConnectionStore",
    frozenset({"airtable.records.list"}),
    (("airtable", "Airtable"),),
    "Connected Airtable account",
    ("airtable account",),
    "airtable",
    "airtable_subject",
    ("airtable", "airtable-read"),
    ("airtable:%", "airtable-read:%"),
    "airtable_plan",
    metadata_retention="transient-only",
)
TODOIST = ReadProvider(
    "todoist-read", "todoist", "todoist", "todoist",
    "todoist_provider", "TodoistConnector", "todoist_connection", "TodoistConnectionStore",
    frozenset({"todoist.tasks.list"}),
    (("todoist", "Todoist"),), "Connected Todoist account", ("todoist account",),
    "todoist", "todoist_subject", ("todoist", "todoist-read"),
    ("todoist:%", "todoist-read:%"), "todoist_plan", metadata_retention="transient-only",
)
FIGMA = ReadProvider(
    "figma-read", "figma", "figma", "figma",
    "figma_provider", "FigmaConnector", "figma_connection", "FigmaConnectionStore",
    frozenset({"figma.file.get"}), (("figma", "Figma"),),
    "Connected Figma account", ("figma account",), "figma", "figma_subject",
    ("figma", "figma-read"), ("figma:%", "figma-read:%"), "figma_plan",
    metadata_retention="transient-only",
)
ZOOM = ReadProvider(
    "zoom-read", "zoom", "zoom", "zoom",
    "zoom_provider", "ZoomConnector", "zoom_connection", "ZoomConnectionStore",
    frozenset({"zoom.meetings.list"}), (("zoom", "Zoom"),),
    "Connected Zoom account", ("zoom account",), "zoom", "zoom_subject",
    ("zoom", "zoom-read"), ("zoom:%", "zoom-read:%"), "zoom_plan",
    ("subject", "zoom_account_id"), metadata_retention="transient-only",
)
HUBSPOT = ReadProvider(
    "hubspot-read", "hubspot", "hubspot", "hubspot",
    "hubspot_provider", "HubSpotConnector", "hubspot_connection", "HubSpotConnectionStore",
    frozenset({"hubspot.company.get"}), (("hubspot", "HubSpot"),),
    "Connected HubSpot account", ("hubspot account",), "hubspot", "hubspot_subject",
    ("hubspot", "hubspot-read"), ("hubspot:%", "hubspot-read:%"), "hubspot_plan",
    ("subject", "portal_id", "app_id", "client_id"), metadata_retention="transient-only",
)
JIRA = ReadProvider(
    "jira-read", "jira", "jira", "jira",
    "jira_provider", "JiraConnector", "jira_connection", "JiraConnectionStore",
    frozenset({"jira.issue.get"}), (("jira", "Jira"),),
    "Connected Jira account", ("jira account",), "jira", "jira_subject",
    ("jira", "jira-read"), ("jira:%", "jira-read:%"), "jira_plan",
    ("subject", "cloud_id", "site_url"), metadata_retention="transient-only",
)
CALENDLY = ReadProvider(
    "calendly-read", "calendly", "calendly", "calendly",
    "calendly_provider", "CalendlyConnector", "calendly_connection", "CalendlyConnectionStore",
    frozenset({"calendly.event_type.get"}), (("calendly", "Calendly"),),
    "Connected Calendly account", ("calendly account",), "calendly", "calendly_subject",
    ("calendly", "calendly-read"), ("calendly:%", "calendly-read:%"), "calendly_plan",
    ("subject", "organization_id", "client_id"), metadata_retention="transient-only",
)
MIRO = ReadProvider(
    "miro-read", "miro", "miro", "miro",
    "miro_provider", "MiroConnector", "miro_connection", "MiroConnectionStore",
    frozenset({"miro.board.get"}), (("miro", "Miro"),),
    "Connected Miro account", ("miro account",), "miro", "miro_subject",
    ("miro", "miro-read"), ("miro:%", "miro-read:%"), "miro_plan",
    ("subject", "team_id"), metadata_retention="transient-only",
)
MONDAY = ReadProvider(
    "monday-read", "monday", "monday", "monday",
    "monday_provider", "MondayConnector", "monday_connection", "MondayConnectionStore",
    frozenset({"monday.board.get"}), (("monday", "monday.com"),),
    "Connected monday.com account", ("monday.com account", "monday account"), "monday", "monday_subject",
    ("monday", "monday-read"), ("monday:%", "monday-read:%"), "monday_plan",
    ("subject", "monday_account_id"), metadata_retention="transient-only",
)
BOX = ReadProvider(
    "box-read", "box", "box", "box",
    "box_provider", "BoxConnector", "box_connection", "BoxConnectionStore",
    frozenset({"box.file.get"}), (("box", "Box"),),
    "Connected Box account", ("box account",), "box", "box_subject",
    ("box", "box-read"), ("box:%", "box-read:%"), "box_plan",
    ("subject", "enterprise_id"), metadata_retention="transient-only",
)
MASTODON = ReadProvider(
    "mastodon-read", "mastodon", "mastodon", "mastodon",
    "mastodon_provider", "MastodonConnector", "mastodon_connection", "MastodonConnectionStore",
    frozenset({"mastodon.list.get"}), (("mastodon", "Mastodon"),),
    "Connected Mastodon account", ("mastodon account",), "mastodon", "mastodon_subject",
    ("mastodon", "mastodon-read"), ("mastodon:%", "mastodon-read:%"), "mastodon_plan",
    ("subject", "list_id", "app_id"), metadata_retention="transient-only",
)
VIMEO = ReadProvider(
    "vimeo-read", "vimeo", "vimeo", "vimeo",
    "vimeo_provider", "VimeoConnector", "vimeo_connection", "VimeoConnectionStore",
    frozenset({"vimeo.video.get"}), (("vimeo", "Vimeo"),),
    "Connected Vimeo account", ("vimeo account",), "vimeo", "vimeo_subject",
    ("vimeo", "vimeo-read"), ("vimeo:%", "vimeo-read:%"), "vimeo_plan",
    ("subject", "video_id", "app_id"), metadata_retention="transient-only",
)
SMARTSHEET = ReadProvider(
    "smartsheet-read", "smartsheet", "smartsheet", "smartsheet",
    "smartsheet_provider", "SmartsheetConnector", "smartsheet_connection", "SmartsheetConnectionStore",
    frozenset({"smartsheet.cell.get"}), (("smartsheet", "Smartsheet"),),
    "Connected Smartsheet account", ("smartsheet account",), "smartsheet", "smartsheet_subject",
    ("smartsheet", "smartsheet-read"), ("smartsheet:%", "smartsheet-read:%"), "smartsheet_plan",
    ("subject", "smartsheet_account_id", "client_id", "api_host", "sheet_id", "row_id", "column_id"), metadata_retention="transient-only",
)
ZOTERO = ReadProvider(
    "zotero-read", "zotero", "zotero", "zotero",
    "zotero_provider", "ZoteroConnector", "zotero_connection", "ZoteroConnectionStore",
    frozenset({"zotero.item.get"}), (("zotero", "Zotero"),),
    "Connected Zotero account", ("zotero account",), "zotero", "zotero_subject",
    ("zotero", "zotero-read"), ("zotero:%", "zotero-read:%"), "zotero_plan",
    ("subject", "item_key", "item_type"), metadata_retention="transient-only",
)
WRIKE = ReadProvider(
    "wrike-read", "wrike", "wrike", "wrike",
    "wrike_provider", "WrikeConnector", "wrike_connection", "WrikeConnectionStore",
    frozenset({"wrike.schedule.get"}), (("wrike", "Wrike"),),
    "Connected Wrike account", ("wrike account",), "wrike", "wrike_subject",
    ("wrike", "wrike-read"), ("wrike:%", "wrike-read:%"), "wrike_plan",
    ("subject", "wrike_account_id", "client_id", "api_host", "schedule_id"), metadata_retention="transient-only",
)
LISTS = ReadProvider(
    "microsoft-lists-read", "microsoft-lists", "microsoft_lists", "microsoft_lists",
    "microsoft_lists_provider", "MicrosoftListsConnector", "microsoft_lists_connection", "MicrosoftListsConnectionStore",
    frozenset({"microsoft-lists.list.get", "microsoft-lists.item.get"}), (("microsoft-lists", "Microsoft Lists"),),
    "Connected Microsoft Lists account", ("microsoft lists account",), "microsoft-lists", "microsoft_subject",
    ("microsoft-lists", "microsoft-lists-read"), ("microsoft-lists:%", "microsoft-lists-read:%"), "microsoft_lists_plan",
    ("subject", "tenant_id", "site_id", "list_id", "client_id"), metadata_retention="transient-only",
)
SENTRY = ReadProvider(
    "sentry-read", "sentry", "sentry", "sentry",
    "sentry_provider", "SentryConnector", "sentry_connection", "SentryConnectionStore",
    frozenset({"sentry.organization.get", "sentry.error_count.get"}), (("sentry", "Sentry"),),
    "Connected Sentry account", ("sentry account",), "sentry", "sentry_subject",
    ("sentry", "sentry-read"), ("sentry:%", "sentry-read:%"), "sentry_plan",
    ("subject", "organization_id", "client_id", "region"), metadata_retention="transient-only",
)
SHIFTS = ReadProvider(
    "microsoft-shifts-read", "microsoft-shifts", "shifts", "microsoft_shifts",
    "microsoft_shifts_provider", "MicrosoftShiftsConnector", "microsoft_shifts_connection", "MicrosoftShiftsConnectionStore",
    frozenset({"shifts.shift.get"}), (("shifts", "Microsoft Shifts"),),
    "Connected Microsoft Shifts account", ("microsoft shifts account", "teams shifts account"), "microsoft-shifts", "microsoft_subject",
    ("microsoft-shifts", "microsoft-shifts-read"), ("shifts:%", "microsoft-shifts:%", "microsoft-shifts-read:%"), "microsoft_shifts_plan",
    ("subject", "tenant_id", "team_id", "client_id"), metadata_retention="transient-only",
)
PLANNER = ReadProvider(
    "microsoft-planner-read", "microsoft-planner", "planner", "microsoft_planner",
    "microsoft_planner_provider", "MicrosoftPlannerConnector", "microsoft_planner_connection", "MicrosoftPlannerConnectionStore",
    frozenset({"planner.plan.get"}), (("planner", "Microsoft Planner"),),
    "Connected Microsoft Planner account", ("microsoft planner account",), "microsoft-planner", "microsoft_subject",
    ("microsoft-planner", "microsoft-planner-read"), ("planner:%", "microsoft-planner:%", "microsoft-planner-read:%"), "microsoft_planner_plan",
    ("subject", "tenant_id", "group_id", "client_id"), metadata_retention="transient-only",
)
YOUTUBE = ReadProvider(
    "youtube-read", "youtube", "youtube", "youtube",
    "youtube_provider", "YouTubeConnector", "youtube_connection", "YouTubeConnectionStore",
    frozenset({"youtube.video.get"}), (("youtube", "YouTube"),),
    "Connected YouTube account", ("youtube account",), "youtube", "google_subject",
    ("youtube", "youtube-read"), ("youtube:%", "youtube-read:%"), "youtube_plan",
    ("subject", "channel_id"), metadata_retention="transient-only",
)
SEARCH_CONSOLE = ReadProvider(
    "google-search-console-read", "google-search-console", "search_console", "google_search_console",
    "google_search_console_provider", "GoogleSearchConsoleConnector", "google_search_console_connection", "GoogleSearchConsoleConnectionStore",
    frozenset({"search-console.property.get", "search-console.performance.get"}), (("search-console", "Google Search Console"),),
    "Connected Google Search Console account", ("search console account",), "search-console", "google_subject",
    ("google-search-console", "google-search-console-read"), ("search-console:%", "google-search-console:%", "google-search-console-read:%"), "google_search_console_plan",
    metadata_retention="transient-only",
)
ANALYTICS = ReadProvider(
    "google-analytics-read", "google-analytics", "analytics", "google_analytics",
    "google_analytics_provider", "GoogleAnalyticsConnector", "google_analytics_connection", "GoogleAnalyticsConnectionStore",
    frozenset({"analytics.property.get", "analytics.active_users.get"}), (("analytics", "Google Analytics"),),
    "Connected Google Analytics account", ("google analytics account",), "analytics", "google_subject",
    ("google-analytics", "google-analytics-read"), ("analytics:%", "google-analytics:%", "google-analytics-read:%"), "google_analytics_plan",
    ("subject", "analytics_account_id"), metadata_retention="transient-only",
)
CONFLUENCE = ReadProvider(
    "confluence-read", "confluence", "confluence", "confluence",
    "confluence_provider", "ConfluenceConnector", "confluence_connection", "ConfluenceConnectionStore",
    frozenset({"confluence.page.get"}), (("confluence", "Confluence"),),
    "Connected Confluence account", ("confluence account",), "confluence", "confluence_subject",
    ("confluence", "confluence-read"), ("confluence:%", "confluence-read:%"), "confluence_plan",
    ("subject", "cloud_id", "site_url"), metadata_retention="transient-only",
)
READ_PROVIDERS = (
    CANVAS,
    WORKSPACE,
    GITHUB,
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
    OUTLOOK_CONTACTS,
    TEAMS,
    CHAT,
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
)
BY_NAMESPACE = {spec.namespace: spec for spec in READ_PROVIDERS}
BY_PROVIDER = {spec.provider: spec for spec in READ_PROVIDERS}
BY_OPERATION = {name: spec for spec in READ_PROVIDERS for name in spec.operations}
READ_OPERATIONS = frozenset(BY_OPERATION)


def read_target(operation):
    """Recognize the namespace or its operation prefix, even for unknown ops."""
    if type(operation) is not str:
        return None
    if operation in BY_NAMESPACE:
        return BY_NAMESPACE[operation]
    if "." in operation:
        return next(
            (
                spec
                for spec in READ_PROVIDERS
                if any(operation.startswith(name + ".") for name, _ in spec.apps)
            ),
            None,
        )
    return None
