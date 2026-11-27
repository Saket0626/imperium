# Studio connection directory

**Scope:** authenticated owner-local Studio. This is a directory of
implemented narrow provider contracts and the status of their saved local
authorizations. It is not a count of integrations available in the market,
a provider discovery service, or proof of live reachability.

## Product behavior

Connections are grouped under Work & planning, School and Developer.
The compact directory supports search, All / Saved / Needs setup filters
and an empty state. Each grant family has a separate card; Google Drive
and Docs share one independently admitted Workspace grant, with separate
app-level statuses. The count refers to grant families, not live accounts
or operation count. The six current families are Google Gmail/Calendar,
Google Workspace reads, Canvas, GitHub reads, Notion reads and Microsoft
To Do reads. No other service is listed as implemented.

The host emits a closed metadata-only vance-connections-v1 projection of
current authentication and admission state, with no principal, workspace,
tenant, resource ID, revision, token, credential path, or raw provider
content. The projection labels usable saved authorization independently
of reachability (not checked), setup not configured, disconnected or
verification unavailable. A locked or pending read grant is unavailable,
not inaccurately marked connected or merely missing setup.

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

Reproducible source tests:

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_connection_directory test_pilot_studio_state test_pilot_studio_connections test_pilot_studio_owner test_pilot_workspace_studio test_pilot_canvas_studio test_pilot_offline_owner -q
    .\.venv\Scripts\python.exe ops/test_voice_studio_connection_directory.py --output .vance/studio-connection-directory-<unique-run>

The legacy UI fixture and individual provider browser tests still exercise
their real prior status IDs and exact removal/review pathways.
