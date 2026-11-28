# Studio connection directory

**Scope:** authenticated owner-local Studio. This is a directory of
implemented narrow provider contracts and the status of their saved local
authorizations. It is not a count of integrations available in the market,
a provider discovery service, or proof of live reachability.

## Product behavior

Connections are grouped under Work & planning, School and Developer.
The compact directory supports search, All / Saved / Needs setup / Unavailable
filters and an empty state. Each grant family has a separate card; Google Drive
and Docs share one independently admitted Workspace grant, with separate
app-level statuses. The count refers to connection surfaces, not live accounts,
live setup availability or operation count. At the Trello checkpoint there are
21 surfaces (Google account plus the 20 named read-provider families in the
closed host registry). GitLab subsequently adds one more transient-only
surface and one blocked-setup dependency, followed by Forms (23 surfaces
total). None of these
counts establishes live connections.

The host emits a closed metadata-only vance-connections-v1 projection of
current authentication and admission state, with no principal, workspace,
tenant, resource ID, revision, token, credential path, or raw provider
content. The projection labels usable saved authorization independently
of reachability (not checked), setup not configured, disconnected or
verification unavailable. A locked or pending read grant is unavailable,
not inaccurately marked connected or merely missing setup.

Live setup dependencies are a separate closed host field, not inferred from
authorization or provider reachability. Google Classroom, Microsoft OneNote and
Trello, GitLab and Google Forms have a provider-policy/admission dependency; Discord needs an approved
signed interaction relay; Slack needs a private HTTPS redirect host. These
cards show **Live setup unavailable** and the exact dependency, independently
of any saved authorization. An unconfigured blocked card reads **Not
configured**, not the misleading **Setup needed**. A manually admitted
synthetic grant can correctly show Saved authorization while still showing
the live setup restriction; that does not establish real access.

The summary partitions saved entries, ordinary setup-needed entries, other
blocked-setup entries and other verification-unavailable entries. The filters
are useful independently: Needs setup excludes the blocked surfaces; Unavailable
includes both blocked setup and unverifiable authorization, including a saved
entry with a separate setup dependency. Search includes the exact dependency
and authorization labels. Requirements guides contain no runnable command;
an ordinary setup guide may contain an inert local command template, never
execute it. Neither a setup guide nor an absent dependency establishes live
reachability or free/provider eligibility.

When a separately admitted read grant is eligible for local removal,
the card presents the existing exact review. Cancel changes nothing;
confirm uses the existing protected compare-and-tombstone and current
scope checks, retires saved local provider copies and ends the session.
It is not remote OAuth revocation. No new execution or approval authority
is granted by the directory.

Notion and Microsoft To Do cards offer a local setup guide only in the
explicit normal owner-local review surface. The guides show provider
registration/permission prerequisites and a selectable **inert command
template** for the shipped host launcher. The browser does not open a
provider login, execute a shell command, ingest a token, or provision
anything. Setup must still be deliberately run in a trusted local
terminal; real provider eligibility, owner consent, and protected
credentials remain prerequisites. See [Notion owner setup](notion-owner-setup.md)
and [Microsoft To Do setup](microsoft-todo-setup.md).

Company/private scopes, crew profiles, offline owner sessions, mute
and session end omit directory entries and setup/removal controls.
The browser clears the previous directory, search, guide and proof
when context changes. Offline mode retains the truthful offline
placeholder, not old connected provider details. The host does not
probe provider managers while projecting a private/offline directory.

## Verified local evidence

Current readiness fixture `.vance/studio-connection-readiness-browser-20261128-final/report.json`
passed all five stages (4.80 seconds wall): 21 connection surfaces, exactly five
live setup dependencies, distinct saved authorization and blocked status on the
synthetic Trello grant, setup/saved/unavailable filters and dependency search,
ordinary inert command vs blocked requirements, 390px fit, exact private
snapshot clears directory/guide/search, offline rejoin shows no saved or
dependency metadata, unchanged grants, zero model/provider calls and $0 spend.
Desktop and mobile screenshots were visually inspected. The exact owned
Windows Chrome job verified active processes 11→0 and root wait/exit zero.
The first two attempts are retained: the initial stopped on an incorrect
fixture assumption (Slack and Sheets were genuinely disconnected, not
unconfigured); the second passed normal/filter/mobile behavior but asserted
the private placeholder before the exact private snapshot arrived. Only fixture
expectations and bounded wait were corrected; no production weakening.
`ops/test_studio_connection_readiness_ui.mjs` additionally passes closed
dependency, auth/reachability separation, disjoint counts, malformed/legacy
metadata, filter/search and private/offline projection cases. Contacts, Discord,
OneDrive, Trello and exact saved-target chooser adjacent V8 regressions pass.

Reproduce the current actual fixture with a new output directory:

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe ops/test_voice_studio_connection_readiness.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/<new-readiness-run>

### Historical launch evidence

Actual disposable Chromium owner fixture, both desktop 1440 and mobile
390px: .vance/studio-connection-directory-final-20261127-003833.
See report.json and screenshots connections-desktop.png,
connections-mobile-390.png, todo-local-guide.png and
connection-guide-mobile-390.png. The fixture had five saved grant
families and one implemented setup-needed family; it did not assert
that any live provider was reachable.

Verified search, saved/setup filters, empty results, exact host-derived
status, both inert guides, cancel of an existing local removal review,
normal/private/offline rejoin and clearing on end. Desktop/mobile
screenshots were inspected, and the browser measured no horizontal
overflow at 390px, including the long local command template. No
provider calls, model calls, real credentials, carrier effects or spend.

Current source regression command:

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_connection_directory test_pilot_studio_state test_pilot_studio_connections test_pilot_studio_owner test_pilot_workspace_studio test_pilot_canvas_studio test_pilot_offline_owner -q

The original seven-family browser report remains historical. The executable
`ops/test_voice_studio_connection_directory.py` now compares browser counts,
filters and the Slack requirement against independently projected host registry
and authorization state, while retaining the exact five synthetic saved grants,
inert setup guides, cancelled removal review and private/offline/end checks.
Its refreshed actual Chromium run passed in 6.77 seconds with 21 surfaces and
zero provider calls, model calls or spend: see
`.vance/studio-connection-directory-current-20261128/report.json`. Both owned
browser jobs closed from 11 active processes to zero, root exit code 0.
Individual provider browser tests continue to exercise their exact status IDs
and removal/review pathways.
