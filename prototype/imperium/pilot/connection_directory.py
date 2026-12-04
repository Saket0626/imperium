"""Closed, metadata-only directory of implemented Studio connection surfaces.

This is a projection of the host's already-read saved-authorization status,
not an integration marketplace, provider discovery, live reachability probe,
credential exporter, setup executor, or source of action authority.
"""

from .read_providers import READ_PROVIDERS

VERSION = "vance-connections-v1"
_GROUPS = (
    {"id": "work", "label": "Work & planning"},
    {"id": "school", "label": "School"},
    {"id": "developer", "label": "Developer"},
)
_CARDS = {
    "canvas": ("school", "Canvas LMS", "Courses and assignments", "C"),
    "google-workspace-read": ("work", "Google Workspace", "Drive and Docs · separate read access", "W"),
    "github-read": ("developer", "GitHub", "Repository, issue and pull request metadata", "GH"),
    "notion-read": ("work", "Notion", "Exact page direct text", "N"),
    "microsoft-todo-read": ("work", "Microsoft To Do", "Admitted task lists and task metadata", "T"),
    "slack-read": ("work", "Slack", "Exact public channel reads - HTTPS setup host required", "S"),
    "google-sheets-read": (
        "work",
        "Google Sheets",
        "Exact spreadsheet metadata and entered-value range",
        "GS",
    ),
    "google-contacts-read": (
        "work",
        "Google Contacts",
        "Exact admitted contact record · no recipient binding",
        "GC",
    ),
    "google-tasks-read": ("work", "Google Tasks", "Exact task list metadata and visible task page", "GT"),
    "outlook-mail-read": ("work", "Outlook Mail", "Exact folder counts and basic message metadata", "OM"),
    "discord-read": ("school", "Discord", "Exact public-to-members text channel reads", "D"),
    "dropbox-read": ("work", "Dropbox", "Exact file or folder metadata and bounded folder page", "DB"),
    "google-slides-read": (
        "work",
        "Google Slides",
        "Exact presentation metadata and admitted direct slide text",
        "GL",
    ),
    "outlook-calendar-read": (
        "work",
        "Outlook Calendar",
        "Exact calendar metadata and bounded event window",
        "OC",
    ),
    "linear-read": ("work", "Linear", "Exact project and bounded issue metadata", "L"),
    "asana-read": ("work", "Asana", "Exact project and bounded task metadata", "A"),
    "onedrive-read": ("work", "OneDrive", "Exact owned file/folder metadata and bounded folder page", "OD"),
    "google-classroom-read": (
        "school",
        "Google Classroom",
        "Exact student course and transient coursework metadata",
        "CL",
    ),
    "microsoft-onenote-read": (
        "work",
        "Microsoft OneNote",
        "Exact notebook, section and temporary page metadata",
        "ON",
    ),
    "trello-read": ("work", "Trello", "Exact board and card temporary metadata", "TR"),
    "gitlab-read": ("developer", "GitLab", "Exact member project and temporary issue metadata", "GL"),
    "google-forms-read": ("work", "Google Forms", "Exact temporary form and publication metadata", "GF"),
    "google-chat-read": ("work", "Google Chat", "Exact temporary named-space metadata", "GCH"),
    "microsoft-teams-read": ("work", "Microsoft Teams", "Exact temporary standard channel metadata", "MT"),
    "airtable-read": ("work", "Airtable", "Exact selected scalar fields · one temporary record page", "AT"),
    "todoist-read": ("work", "Todoist", "Exact private project · one temporary active-task page", "TD"),
    "figma-read": ("work", "Figma", "Exact Design file · temporary metadata only", "FG"),
    "zoom-read": ("work", "Zoom", "Own hosted meetings · temporary first page", "ZM"),
    "hubspot-read": ("work", "HubSpot", "Exact company · temporary metadata only", "HS"),
    "jira-read": ("work", "Jira", "Exact Cloud issue · temporary metadata only", "JR"),
    "calendly-read": ("work", "Calendly", "Own solo event type · temporary metadata only", "CY"),
    "miro-read": ("work", "Miro", "Own board · temporary metadata only", "MI"),
    "monday-read": ("work", "monday.com", "Own private board · temporary metadata only", "MO"),
    "box-read": ("work", "Box", "Own file · temporary metadata only", "BX"),
    "mastodon-read": ("work", "Mastodon", "Exact personal follow-list settings", "MS"),
    "vimeo-read": ("work", "Vimeo", "Exact standard video processing metadata", "VM"),
    "smartsheet-read": ("work", "Smartsheet", "Exact literal cell (Business/Enterprise only)", "SM"),
    "zotero-read": ("school", "Zotero", "Exact personal bibliography record", "ZT"),
    "wrike-read": ("work", "Wrike", "Base work schedule (existing entitlement only; not Free)", "WK"),
    "microsoft-lists-read": ("work", "Microsoft Lists", "Exact list and saved item title metadata", "ML"),
    "sentry-read": ("developer", "Sentry", "Exact owner organization and accepted error aggregate", "SE"),
    "microsoft-shifts-read": ("work", "Microsoft Shifts", "Exact self-assigned shared shift times", "SH"),
    "microsoft-planner-read": ("work", "Microsoft Planner", "Exact self-created group plan metadata", "MP"),
    "youtube-read": ("work", "YouTube", "Own selected video title, upload and visibility metadata", "YT"),
    "google-search-console-read": ("work", "Google Search Console", "Exact property and finalized web-search aggregate", "SC"),
    "google-analytics-read": ("work", "Google Analytics", "Exact property and active-user aggregate - temporary", "GA"),
    "confluence-read": ("work", "Confluence", "Own current page · temporary metadata only", "CF"),
    "outlook-contacts-read": (
        "work",
        "Outlook Contacts",
        "Exact temporary contact name, company and job metadata",
        "OX",
    ),
}
_SETUP_GUIDES = {
    "notion-read": "notion",
    "microsoft-todo-read": "microsoft-todo",
    "google-sheets-read": "google-sheets",
    "google-contacts-read": "google-contacts",
    "google-tasks-read": "google-tasks",
    "outlook-mail-read": "outlook-mail",
    "discord-read": "discord",
    "dropbox-read": "dropbox",
    "google-slides-read": "google-slides",
    "outlook-calendar-read": "outlook-calendar",
    "linear-read": "linear",
    "asana-read": "asana",
    "onedrive-read": "onedrive",
    "google-classroom-read": "google-classroom",
    "microsoft-onenote-read": "microsoft-onenote",
    "trello-read": "trello",
    "gitlab-read": "gitlab",
    "google-forms-read": "google-forms",
    "google-chat-read": "google-chat",
    "outlook-contacts-read": "outlook-contacts",
    "microsoft-teams-read": "microsoft-teams",
    "airtable-read": "airtable",
    "todoist-read": "todoist",
    "figma-read": "figma",
    "zoom-read": "zoom",
    "hubspot-read": "hubspot",
    "jira-read": "jira",
    "calendly-read": "calendly",
    "miro-read": "miro",
    "monday-read": "monday",
    "box-read": "box",
    "mastodon-read": "mastodon",
    "vimeo-read": "vimeo",
    "smartsheet-read": "smartsheet",
    "zotero-read": "zotero",
    "wrike-read": "wrike",
    "microsoft-lists-read": "microsoft-lists",
    "sentry-read": "sentry",
    "microsoft-shifts-read": "microsoft-shifts",
    "microsoft-planner-read": "microsoft-planner",
    "youtube-read": "youtube",
    "google-search-console-read": "google-search-console",
    "google-analytics-read": "google-analytics",
    "confluence-read": "confluence",
}
_STATES = {"connected", "disconnected", "not-configured", "unavailable"}
_SETUP_DEPENDENCIES = {
    "google-classroom-read": "provider-policy-and-admission",
    "microsoft-onenote-read": "provider-policy-and-admission",
    "trello-read": "provider-policy-and-admission",
    "gitlab-read": "provider-policy-and-admission",
    "google-forms-read": "provider-policy-and-admission",
    "google-chat-read": "provider-policy-and-admission",
    "outlook-contacts-read": "provider-policy-and-admission",
    "microsoft-teams-read": "provider-policy-and-admission",
    "airtable-read": "provider-policy-and-admission",
    "todoist-read": "provider-policy-and-admission",
    "figma-read": "provider-policy-and-admission",
    "zoom-read": "provider-policy-and-admission",
    "hubspot-read": "provider-policy-and-admission",
    "jira-read": "provider-policy-and-admission",
    "calendly-read": "provider-policy-and-admission",
    "miro-read": "provider-policy-and-admission",
    "monday-read": "provider-policy-and-admission",
    "box-read": "provider-policy-and-admission",
    "mastodon-read": "provider-policy-and-admission",
    "vimeo-read": "provider-policy-and-admission",
    "smartsheet-read": "provider-policy-and-admission",
    "zotero-read": "provider-policy-and-admission",
    "wrike-read": "provider-policy-and-admission",
    "microsoft-lists-read": "provider-policy-and-admission",
    "sentry-read": "provider-policy-and-admission",
    "microsoft-shifts-read": "provider-policy-and-admission",
    "microsoft-planner-read": "provider-policy-and-admission",
    "youtube-read": "provider-policy-and-admission",
    "google-search-console-read": "provider-policy-and-admission",
    "google-analytics-read": "provider-policy-and-admission",
    "confluence-read": "provider-policy-and-admission",
    "discord-read": "signed-interaction-relay",
    "slack-read": "private-https-redirect",
}


def _state(status):
    value = status.get("state") if type(status) is dict else None
    return value if type(value) is str and value in _STATES else "unavailable"


def _entry(namespace, group, label, summary, mark, status, apps, removable, guide):
    return {
        "namespace": namespace,
        "group": group,
        "label": label,
        "summary": summary,
        "mark": mark,
        "authorization": status,
        # No live provider request takes place during this projection.
        "reachability": "not-checked",
        "apps": apps,
        "removable": bool(removable and status == "connected"),
        "setup_guide": guide,
        # Independent from saved grant status or live reachability. This is
        # a closed capability dependency, never a provider-supplied reason.
        "setup_dependency": _SETUP_DEPENDENCIES.get(namespace),
    }


def project(google, read_statuses, removable, *, visibility, guided_setup=False):
    """Do not expose even saved status in an unavailable/private/offline context."""
    if type(visibility) is not str or visibility not in {"normal", "offline", "private", "unavailable"}:
        visibility = "unavailable"
    if visibility != "normal":
        return {"version": VERSION, "visibility": visibility, "groups": [], "entries": []}
    removable_names = {
        entry["namespace"]
        for entry in removable
        if type(entry) is dict and type(entry.get("namespace")) is str
    }
    google_state = _state(google)
    entries = [
        _entry(
            "google",
            "work",
            "Google account",
            "Gmail and Calendar · reviewed actions",
            "G",
            google_state,
            [{"id": "google", "label": "Gmail & Calendar", "authorization": google_state}],
            False,
            None,
        )
    ]
    for spec in READ_PROVIDERS:
        info = read_statuses.get(spec.namespace)
        status = "not-configured" if info is None else _state(info)
        if spec.namespace in _CARDS:
            group, label, summary, mark = _CARDS[spec.namespace]
        else:
            # New registry members still require an explicit documented
            # directory card before being presented as supported surfaces.
            continue
        raw_apps = info.get("apps") if type(info) is dict else None
        if spec.namespace == "canvas":
            apps = [{"id": "canvas", "label": "Canvas", "authorization": status}]
        else:
            apps = [
                {
                    "id": app_id,
                    "label": app_label,
                    "authorization": (
                        raw_apps[app_id]
                        if type(raw_apps) is dict
                        and type(raw_apps.get(app_id)) is str
                        and raw_apps[app_id] in _STATES
                        else "not-configured"
                        if status in {"not-configured", "connected", "disconnected"}
                        else "unavailable"
                    ),
                }
                for app_id, app_label in spec.apps
            ]
        entries.append(
            _entry(
                spec.namespace,
                group,
                label,
                summary,
                mark,
                status,
                apps,
                spec.namespace in removable_names,
                _SETUP_GUIDES.get(spec.namespace) if guided_setup is True else None,
            )
        )
    return {
        "version": VERSION,
        "visibility": visibility,
        "groups": [dict(group) for group in _GROUPS],
        "entries": entries,
    }
