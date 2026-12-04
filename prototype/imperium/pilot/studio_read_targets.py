"""Local-only composer suggestions from exact existing read admissions.

The projection is transient and does not query a provider, discover a target,
create work, store an alias, select a recipient, or grant permission. The
ordinary typed literal request and independent action review remain mandatory.
"""

import sqlite3

from .contracts import ProviderError
from .read_providers import (
    CONTACTS,
    SHEETS,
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
)
from .studio_connections import _current


SUPPORTED = frozenset(
    (
        CONTACTS.namespace,
        SHEETS.namespace,
        TASKS.namespace,
        OUTLOOK_MAIL.namespace,
        DISCORD.namespace,
        DROPBOX.namespace,
        SLIDES.namespace,
        OUTLOOK_CALENDAR.namespace,
        LINEAR.namespace,
        ASANA.namespace,
        ONEDRIVE.namespace,
        CLASSROOM.namespace,
        ONENOTE.namespace,
        TRELLO.namespace,
        GITLAB.namespace,
        FORMS.namespace,
        CHAT.namespace,
        OUTLOOK_CONTACTS.namespace,
        TEAMS.namespace,
        AIRTABLE.namespace,
        TODOIST.namespace,
        FIGMA.namespace,
        ZOOM.namespace,
        HUBSPOT.namespace,
        JIRA.namespace,
        CALENDLY.namespace,
        MIRO.namespace,
        MONDAY.namespace,
        BOX.namespace,
        MASTODON.namespace,
        VIMEO.namespace,
        SMARTSHEET.namespace,
        ZOTERO.namespace,
        WRIKE.namespace,
        LISTS.namespace,
        SENTRY.namespace,
        SHIFTS.namespace,
        PLANNER.namespace,
        YOUTUBE.namespace,
        SEARCH_CONSOLE.namespace,
        ANALYTICS.namespace,
        CONFLUENCE.namespace,
    )
)
MAX_TARGETS = 20


def _choices(namespace, grant):
    if namespace == TASKS.namespace:
        from .google_tasks_provider import METADATA, TASKS_LIST

        return (
            TASKS,
            "List",
            tuple(
                (
                    value,
                    (
                        (
                            METADATA,
                            "Prepare list metadata",
                            f"Read Google Tasks metadata for list ID {value}",
                        ),
                        (
                            TASKS_LIST,
                            "Prepare 10-task page",
                            f"Read 10 tasks from Google Tasks list ID {value}",
                        ),
                    ),
                )
                for value in grant.tasklist_ids
            ),
        )
    if namespace == CONTACTS.namespace:
        from .google_contacts_provider import CONTACT_GET

        return (
            CONTACTS,
            "Contact record",
            tuple(
                (
                    value.resource_name,
                    (
                        (
                            CONTACT_GET,
                            "Prepare contact read",
                            f"Read Google Contacts resource {value.resource_name}",
                        ),
                    ),
                )
                for value in grant.contacts
            ),
        )
    if namespace == SHEETS.namespace:
        from .google_sheets_provider import METADATA

        return (
            SHEETS,
            "Spreadsheet",
            tuple(
                (
                    value,
                    (
                        (
                            METADATA,
                            "Prepare sheet metadata",
                            f"Read Google Sheets metadata for spreadsheet ID {value}",
                        ),
                    ),
                )
                for value in grant.spreadsheet_ids
            ),
        )
    if namespace == OUTLOOK_MAIL.namespace:
        from .outlook_mail_provider import FOLDER_GET, MESSAGES_LIST

        return (
            OUTLOOK_MAIL,
            "Folder",
            tuple(
                (
                    value,
                    (
                        (
                            FOLDER_GET,
                            "Prepare folder metadata",
                            f'Read Outlook Mail metadata for folder ID "{value}"',
                        ),
                        (
                            MESSAGES_LIST,
                            "Prepare 5-message page",
                            f'Read 5 Outlook Mail messages from folder ID "{value}"',
                        ),
                    ),
                )
                for value in grant.folder_ids
            ),
        )
    if namespace == DISCORD.namespace:
        from .discord_provider import CHANNEL_GET, MESSAGES_LIST

        return (
            DISCORD,
            "Channel",
            tuple(
                (
                    value,
                    (
                        (
                            CHANNEL_GET,
                            "Prepare channel metadata",
                            f"Read Discord metadata for channel ID {value}",
                        ),
                        (
                            MESSAGES_LIST,
                            "Prepare 5-message page",
                            f"Read 5 Discord messages from channel ID {value}",
                        ),
                    ),
                )
                for value in grant.channel_ids
            ),
        )
    if namespace == DROPBOX.namespace:
        from .dropbox_provider import METADATA_GET, FOLDER_LIST

        return (
            DROPBOX,
            "Item",
            tuple(
                (
                    value.item_id,
                    (
                        (
                            METADATA_GET,
                            "Prepare item metadata",
                            f"Read Dropbox metadata for item ID {value.item_id}",
                        ),
                        *(
                            (
                                (
                                    FOLDER_LIST,
                                    "Prepare 10-item page",
                                    f"List 10 Dropbox items from folder ID {value.item_id}",
                                ),
                            )
                            if value.kind == "folder"
                            else ()
                        ),
                    ),
                )
                for value in grant.items
            ),
        )
    if namespace == SLIDES.namespace:
        from .google_slides_provider import PRESENTATION_GET, PAGE_READ

        return (
            SLIDES,
            "Presentation",
            tuple(
                (
                    binding.presentation_id,
                    (
                        (
                            PRESENTATION_GET,
                            "Prepare presentation metadata",
                            f"Read Google Slides metadata for presentation ID {binding.presentation_id}",
                        ),
                        *(
                            (
                                PAGE_READ,
                                f"Prepare saved page {number} text",
                                f"Read Google Slides text from presentation ID {binding.presentation_id} page ID {page}",
                            )
                            for number, page in enumerate(binding.page_ids, 1)
                        ),
                    ),
                )
                for binding in grant.presentations
            ),
        )
    if namespace == OUTLOOK_CALENDAR.namespace:
        from .outlook_calendar_provider import CALENDAR_GET

        return (
            OUTLOOK_CALENDAR,
            "Calendar",
            tuple(
                (
                    value,
                    (
                        (
                            CALENDAR_GET,
                            "Prepare calendar metadata",
                            f'Read Outlook Calendar metadata for calendar ID "{value}"',
                        ),
                    ),
                )
                for value in grant.calendar_ids
            ),
        )
    if namespace == LINEAR.namespace:
        from .linear_provider import PROJECT_GET, ISSUES_LIST

        return (
            LINEAR,
            "Project",
            tuple(
                (
                    value,
                    (
                        (
                            PROJECT_GET,
                            "Prepare project metadata",
                            f"Read Linear metadata for project ID {value}",
                        ),
                        (
                            ISSUES_LIST,
                            "Prepare issue metadata",
                            f"Read Linear issues from project ID {value} limit 10",
                        ),
                    ),
                )
                for value in grant.project_ids
            ),
        )
    if namespace == ASANA.namespace:
        from .asana_provider import PROJECT_GET, TASKS_LIST

        return (
            ASANA,
            "Project",
            tuple(
                (
                    value,
                    (
                        (
                            PROJECT_GET,
                            "Prepare project metadata",
                            f"Read Asana metadata for project ID {value}",
                        ),
                        (
                            TASKS_LIST,
                            "Prepare task metadata",
                            f"Read Asana tasks from project ID {value} limit 10",
                        ),
                    ),
                )
                for value in grant.project_ids
            ),
        )
    if namespace == ONEDRIVE.namespace:
        from .onedrive_provider import ITEM_GET, FOLDER_LIST

        return (
            ONEDRIVE,
            "Item",
            tuple(
                (
                    binding.item_id,
                    (
                        (
                            ITEM_GET,
                            "Prepare item metadata",
                            f'Read OneDrive metadata for item ID "{binding.item_id}"',
                        ),
                        *(
                            (
                                (
                                    FOLDER_LIST,
                                    "Prepare 10-item page",
                                    f'Read OneDrive children from folder ID "{binding.item_id}" limit 10',
                                ),
                            )
                            if binding.kind == "folder"
                            else ()
                        ),
                    ),
                )
                for binding in grant.items
            ),
        )
    if namespace == CLASSROOM.namespace:
        from .google_classroom_provider import COURSE_GET, COURSEWORK_LIST

        return (
            CLASSROOM,
            "Course",
            tuple(
                (
                    value,
                    (
                        (
                            COURSE_GET,
                            "Prepare course metadata",
                            f"Read Google Classroom metadata for course ID {value}",
                        ),
                        (
                            COURSEWORK_LIST,
                            "Prepare coursework metadata",
                            f"Read Google Classroom coursework from course ID {value} limit 10",
                        ),
                    ),
                )
                for value in grant.course_ids
            ),
        )
    if namespace == ONENOTE.namespace:
        from .microsoft_onenote_provider import NOTEBOOK_GET, SECTION_GET, PAGES_LIST

        return (
            ONENOTE,
            "Saved target",
            (
                *(
                    (
                        value,
                        (
                            (
                                NOTEBOOK_GET,
                                "Prepare notebook metadata",
                                f'Read OneNote notebook metadata for notebook ID "{value}"',
                            ),
                        ),
                    )
                    for value in grant.notebooks
                ),
                *(
                    (
                        binding.section_id,
                        (
                            (
                                SECTION_GET,
                                "Prepare section metadata",
                                f'Read OneNote section metadata for notebook ID "{binding.notebook_id}" '
                                f'section ID "{binding.section_id}"',
                            ),
                            (
                                PAGES_LIST,
                                "Prepare 10-page metadata",
                                f'Read OneNote pages from notebook ID "{binding.notebook_id}" '
                                f'section ID "{binding.section_id}" limit 10',
                            ),
                        ),
                    )
                    for binding in grant.sections
                ),
            ),
        )
    if namespace == TRELLO.namespace:
        from .trello_provider import BOARD_GET, CARD_GET

        return (
            TRELLO,
            "Saved target",
            (
                *(
                    (
                        value,
                        (
                            (
                                BOARD_GET,
                                "Prepare board metadata",
                                f'Read Trello board metadata for board ID "{value}"',
                            ),
                        ),
                    )
                    for value in grant.boards
                ),
                *(
                    (
                        binding.card_id,
                        (
                            (
                                CARD_GET,
                                "Prepare card metadata",
                                f'Read Trello card metadata for board ID "{binding.board_id}" '
                                f'card ID "{binding.card_id}"',
                            ),
                        ),
                    )
                    for binding in grant.cards
                ),
            ),
        )
    if namespace == GITLAB.namespace:
        from .gitlab_provider import PROJECT_GET, ISSUES_LIST

        return (
            GITLAB,
            "Project",
            tuple(
                (
                    binding.full_path,
                    (
                        (
                            PROJECT_GET,
                            "Prepare project metadata",
                            f'Read GitLab project metadata for project path "{binding.full_path}"',
                        ),
                        (
                            ISSUES_LIST,
                            "Prepare 10-issue metadata",
                            f'Read GitLab issues from project path "{binding.full_path}" limit 10',
                        ),
                    ),
                )
                for binding in grant.projects
            ),
        )
    if namespace == FORMS.namespace:
        from .google_forms_provider import FORM_GET

        return (
            FORMS,
            "Form",
            tuple(
                (
                    value,
                    (
                        (
                            FORM_GET,
                            "Prepare form metadata",
                            f'Read Google Forms metadata for form ID "{value}"',
                        ),
                    ),
                )
                for value in grant.form_ids
            ),
        )
    if namespace == CHAT.namespace:
        from .google_chat_provider import SPACE_GET

        return (
            CHAT,
            "Space",
            tuple(
                (
                    value,
                    (
                        (
                            SPACE_GET,
                            "Prepare space metadata",
                            f'Read Google Chat space metadata for space ID "{value}"',
                        ),
                    ),
                )
                for value in grant.space_ids
            ),
        )
    if namespace == TEAMS.namespace:
        from .microsoft_teams_provider import CHANNEL_GET

        return (
            TEAMS,
            "Saved target",
            tuple(
                (
                    pair.channel_id.split("@")[0],
                    (
                        (
                            CHANNEL_GET,
                            "Prepare channel metadata",
                            f'Read Microsoft Teams channel metadata for team ID "{pair.team_id}" channel ID "{pair.channel_id}"',
                        ),
                    ),
                )
                for pair in grant.channels
            ),
        )
    if namespace == MASTODON.namespace:
        from .mastodon_provider import LIST_GET
        return (MASTODON, "List", ((grant.list_id, ((LIST_GET, "Prepare list metadata", f'Read Mastodon list metadata ID "{grant.list_id}"'),)),))
    if namespace == VIMEO.namespace:
        from .vimeo_provider import VIDEO_GET
        return (VIMEO, "Video", ((grant.video_id, ((VIDEO_GET, "Prepare video metadata", f'Read Vimeo video metadata ID "{grant.video_id}"'),)),))
    if namespace == SMARTSHEET.namespace:
        from .smartsheet_provider import CELL_GET
        return (SMARTSHEET, "Sheet", ((grant.sheet_id, ((CELL_GET, "Prepare selected cell", f'Read Smartsheet cell sheet ID "{grant.sheet_id}" row ID "{grant.row_id}" column ID "{grant.column_id}"'),)),))
    if namespace == ZOTERO.namespace:
        from .zotero_provider import ITEM_GET
        return (ZOTERO, "Item", ((grant.item_key, ((ITEM_GET, "Prepare bibliography record", f'Read Zotero bibliography item key "{grant.item_key}"'),)),))
    if namespace == WRIKE.namespace:
        from .wrike_provider import SCHEDULE_GET
        return (WRIKE, "Schedule", ((grant.schedule_id, ((SCHEDULE_GET, "Prepare base schedule", f'Read Wrike base work schedule ID "{grant.schedule_id}"'),)),))
    if namespace == LISTS.namespace:
        from .microsoft_lists_provider import LIST_GET, ITEM_GET
        commands = ((LIST_GET, "Prepare list metadata", f'Read Microsoft Lists metadata for list ID "{grant.list_id}"'),) + tuple(
            (ITEM_GET, f"Prepare saved item {number} title", f'Read Microsoft Lists item title for list ID "{grant.list_id}" item ID "{item.item_id}"')
            for number, item in enumerate(grant.items, 1)
        )
        return (LISTS, "List", ((grant.list_id, commands),))
    if namespace == SENTRY.namespace:
        from .sentry_provider import ORG_GET
        return (SENTRY, "Organization", ((grant.organization_id, ((ORG_GET, "Prepare organization metadata", f'Read Sentry metadata for organization ID "{grant.organization_id}"'),)),))
    if namespace == SHIFTS.namespace:
        from .microsoft_shifts_provider import SHIFT_GET
        return (SHIFTS, "Saved target", tuple(
            (target, ((SHIFT_GET, "Prepare shared shift times", f'Read Microsoft Shifts metadata for team ID "{grant.team_id}" shift ID "{target}"'),))
            for target in grant.shift_ids
        ))
    if namespace == PLANNER.namespace:
        from .microsoft_planner_provider import PLAN_GET
        return (PLANNER, "Plan", tuple(
            (target, ((PLAN_GET, "Prepare plan metadata", f'Read Microsoft Planner metadata for plan ID "{target}"'),))
            for target in grant.plan_ids
        ))
    if namespace == YOUTUBE.namespace:
        from .youtube_provider import VIDEO_GET
        return (YOUTUBE, "Video", tuple(
            (target, ((VIDEO_GET, "Prepare video metadata", f'Read YouTube metadata for video ID "{target}"'),))
            for target in grant.video_ids
        ))
    if namespace == SEARCH_CONSOLE.namespace:
        from .google_search_console_provider import PROPERTY_GET
        return (SEARCH_CONSOLE, "Property", tuple(
            (target, ((PROPERTY_GET, "Prepare property metadata", f'Read Google Search Console metadata for property "{target}"'),))
            for target in grant.property_ids
        ))
    if namespace == ANALYTICS.namespace:
        from .google_analytics_provider import PROPERTY_GET

        return (ANALYTICS, "Property", tuple(
            (target, ((PROPERTY_GET, "Prepare property metadata", f'Read Google Analytics metadata for property ID "{target}"'),))
            for target in grant.property_ids
        ))
    if namespace == CONFLUENCE.namespace:
        from .confluence_provider import PAGE_GET

        return (CONFLUENCE, "Page", tuple(
            (target, ((PAGE_GET, "Prepare page metadata", f'Read Confluence metadata for page ID "{target}"'),))
            for target in grant.targets
        ))
    if namespace == BOX.namespace:
        from .box_provider import FILE_GET

        return (BOX, "File", tuple(
            (target, ((FILE_GET, "Prepare file metadata", f'Read Box metadata for file ID "{target}"'),))
            for target in grant.targets
        ))
    if namespace == MONDAY.namespace:
        from .monday_provider import BOARD_GET

        return (MONDAY, "Board", tuple(
            (target, ((BOARD_GET, "Prepare board metadata", f'Read monday.com metadata for board ID "{target}"'),))
            for target in grant.targets
        ))
    if namespace == MIRO.namespace:
        from .miro_provider import BOARD_GET

        return (MIRO, "Board", tuple(
            (target, ((BOARD_GET, "Prepare board metadata", f'Read Miro metadata for board ID "{target}"'),))
            for target in grant.targets
        ))
    if namespace == CALENDLY.namespace:
        from .calendly_provider import EVENT_TYPE_GET

        return (CALENDLY, "Event type", tuple(
            (target, ((EVENT_TYPE_GET, "Prepare event type metadata", f'Read Calendly metadata for event type ID "{target}"'),))
            for target in grant.targets
        ))
    if namespace == JIRA.namespace:
        from .jira_provider import ISSUE_GET

        return (JIRA, "Issue", tuple(
            (target, ((ISSUE_GET, "Prepare issue metadata", f'Read Jira metadata for issue ID "{target}"'),))
            for target in grant.targets
        ))
    if namespace == HUBSPOT.namespace:
        from .hubspot_provider import COMPANY_GET

        return (HUBSPOT, "Company", tuple(
            (target, ((COMPANY_GET, "Prepare company metadata", f'Read HubSpot metadata for company ID "{target}"'),))
            for target in grant.targets
        ))
    if namespace == ZOOM.namespace:
        from .zoom_provider import MEETINGS_LIST

        return (ZOOM, "Account", ((grant.subject, ((MEETINGS_LIST, "Prepare 5-meeting page",
            f'Read Zoom upcoming hosted meetings for user ID "{grant.subject}" limit 5'),)),))
    if namespace == FIGMA.namespace:
        from .figma_provider import FILE_GET

        return (FIGMA, "File", tuple(
            (target, ((FILE_GET, "Prepare file metadata", f'Read Figma metadata for file key "{target}"'),))
            for target in grant.targets
        ))
    if namespace == TODOIST.namespace:
        from .todoist_provider import TASKS_LIST

        return (TODOIST, "Project", tuple(
            (target, ((TASKS_LIST, "Prepare 5-task page", f'Read Todoist active tasks for project ID "{target}" limit 5'),))
            for target in grant.targets
        ))
    if namespace == AIRTABLE.namespace:
        from .airtable_provider import RECORDS_LIST

        return (
            AIRTABLE,
            "Table",
            tuple(
                (
                    target.table_id,
                    (
                        (
                            RECORDS_LIST,
                            "Prepare 5-record page",
                            f'Read Airtable records for base ID "{target.base_id}" table ID "{target.table_id}" field IDs "{",".join(target.field_ids)}" limit 5',
                        ),
                    ),
                )
                for target in grant.targets
            ),
        )
    if namespace == OUTLOOK_CONTACTS.namespace:
        from .outlook_contacts_provider import CONTACT_GET

        return (
            OUTLOOK_CONTACTS,
            "Contact record",
            tuple(
                (
                    value,
                    (
                        (
                            CONTACT_GET,
                            "Prepare contact metadata",
                            f'Read Outlook Contacts metadata for contact ID "{value}"',
                        ),
                    ),
                )
                for value in grant.contact_ids
            ),
        )
    raise ValueError("unsupported-local-targets")


def project(session, namespace, scope, generation):
    """Show bounded owner-reviewed IDs, never a credential or external data.

    Check active session, private/mute state, grant admission and configuration
    before and after materializing the exact selectors. The supplied live
    generation also binds it to the current browser turn, not a stale reply.
    """
    if (
        type(namespace) is not str
        or namespace not in SUPPORTED
        or type(scope) is not int
        or type(generation) is not int
        or scope < 0
        or generation < 0
    ):
        return None
    try:
        with session.lock:
            if session.generation != generation or session.busy or session.listening_context is not None:
                return None
            initial = _current(session, namespace, scope)
            if initial is None:
                return None
            manager, proof = initial
            grant = manager.load(session.account_id)
            if (
                grant is None
                or grant.namespace != namespace
                or grant.account_id != session.account_id
                or grant.revision != proof["revision"]
                or grant.account_epoch != proof["admission"]
            ):
                return None
            spec, label, choices = _choices(namespace, grant)
            limit = 2 * MAX_TARGETS if spec in (ONENOTE, TRELLO) else MAX_TARGETS
            if not 1 <= len(choices) <= limit:
                return None
            plan = spec.plan()
            contracts = getattr(session.pilot, spec.runtime + "_capabilities", {})
            targets = []
            for number, (value, suggestions) in enumerate(choices, 1):
                commands = []
                for operation, title, command in suggestions:
                    contract = contracts.get(operation)
                    if type(contract) is not dict or not set(contract.get("scopes", ())) <= grant.scopes:
                        continue
                    args = plan.exact_arguments(command, operation)
                    if args is None or not plan.matches_admitted(grant, args):
                        return None
                    commands.append({"label": title, "text": command})
                if commands:
                    tail = value[-6:] if len(value) > 6 else "•••"
                    targets.append({"label": f"{label} {number} · …{tail}", "commands": commands})
            final = _current(session, namespace, scope)
            if not targets or final is None or final[0] is not manager or final[1] != proof:
                return None
            if session.generation != generation:
                return None
            return {
                "namespace": namespace,
                "scope": scope,
                "generation": generation,
                "targets": targets,
            }
    except (ProviderError, OSError, sqlite3.Error, AttributeError, ValueError, TypeError):
        return None
