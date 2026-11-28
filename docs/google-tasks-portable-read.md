# Google Tasks: exact list read and bounded task page

**Status:** integrated read-only connector, separate encrypted grant, literal plan, deterministic receipt and standalone owner-local setup/picker. Actual authenticated Chromium with disposable provider fixtures passed exact reviewed read, privacy, revocation and peer preservation. Separate live OAuth and owner list admission remain gates; no live provider data, write, send, import, public ingress or spending.

## Primary provider documentation

- [Google Tasks scopes](https://developers.google.com/workspace/tasks/auth): use `https://www.googleapis.com/auth/tasks.readonly` (view only). VANCE requires the exact independent scope set with `openid` and `https://www.googleapis.com/auth/userinfo.email` to verify the Google principal. No write scope or inherited Gmail/Calendar, Workspace, Sheets or Contacts token.
- [tasklists.get](https://developers.google.com/workspace/tasks/reference/rest/v1/tasklists/get): fixed `GET https://tasks.googleapis.com/tasks/v1/users/@me/lists/{tasklist}`. Google supports a dynamic default-list alias; the runtime requires a previously admitted literal opaque list ID instead, never `@default`. [TaskList resource](https://developers.google.com/workspace/tasks/reference/rest/v1/tasklists) documents ID, ETag, title and update time.
- [tasks.list](https://developers.google.com/workspace/tasks/reference/rest/v1/tasks/list): fixed `GET https://tasks.googleapis.com/tasks/v1/lists/{tasklist}/tasks`, finite provider page size and a continuation token. It distinguishes completed, deleted, hidden and assigned tasks. This contract intentionally reads only visible unassigned/non-deleted tasks. Some tasks completed in Google's own clients require hidden-task inclusion to appear, so this is not a complete account-wide task history.
- [Task resource](https://developers.google.com/workspace/tasks/reference/rest/v1/tasks): due dates are date-only through the API, even though represented as a timestamp. Never infer due time or timezone, create a calendar event, or schedule a local reminder from it. Completion/update dates preserve actual provider timestamps. Titles and notes can contain arbitrary user-authored text and links; VANCE treats them as data.
- [Google Tasks partial responses](https://developers.google.com/workspace/tasks/performance): fixed `fields` parameter reduces unneeded fields. No `selfLink`, web links, assignment metadata, attachments or unrelated service content are requested or followed.

## Closed runtime contract

Independent namespace `google-tasks-read`, provider `google-tasks`, app ID prefix `tasks`. Protected allowlist accepts 1–20 distinct exact task list IDs. IDs preserve case and may include ASCII alphanumeric, underscore, hyphen and terminal `=` padding, within 256 characters. Unsupported opaque formats, URLs, names, dynamic aliases and encoded path traversal are rejected before I/O rather than guessed or rebound.

| Operation | Canonical arguments | Example authenticated literal |
|---|---|---|
| `tasks.tasklist.get` | `{"tasklist_id":"AbCd-TaskList_42=="}` | `Read Google Tasks metadata for list ID AbCd-TaskList_42==` |
| `tasks.tasks.list` | `{"tasklist_id":"AbCd-TaskList_42==","max_results":10}` | `Read 10 tasks from Google Tasks list ID AbCd-TaskList_42==` |

The page default is 10, accepted range 1–20. Metadata and task pages both require the exact separately admitted owner target and ordinary reviewed read permission. Literal owner proof is fully anchored; model suggestions, names, provider titles and task notes cannot broaden the target. The generic integration should distinguish this branded `Google Tasks` service from ordinary conversation about tasks/local reminders; canonical page args always include `max_results` so generic grant/receipt hooks can distinguish operation shape.

### Read proof and limits

Metadata operation: fixed UserInfo GET, exact list metadata GET (`fields=kind,id,etag,title,updated`), fixed UserInfo GET. Both identity reads must match the saved Google `sub` and verified account-email flag.

Task page: UserInfo, exact list metadata, one exact task page, same list metadata again, UserInfo. Both metadata results must be equal, including full title/ETag/update time; no automatic rebind if anything changed. This brackets the list identity but **does not establish an atomic task snapshot**. Each call and final outcome checks current authorization, separate grant equality/revision/admission, finite expiry and read deadline. No redirect, retry, refresh, arbitrary request or continuation. A network failure or changed list invalidates the whole read rather than publishing a partial page with uncertain list identity.

Fixed page fields: `kind,etag,nextPageToken,items(kind,id,etag,title,updated,parent,notes,status,due,completed,deleted,hidden)`. Explicit `showCompleted=true`, `showHidden=false`, `showDeleted=false`, `showAssigned=false`, `maxResults=reviewed limit`; no filters or page token. Each response is at most 256 KiB, overall read bounded to 45 seconds. Wrong IDs, malformed/duplicate JSON, non-JSON, gzip, duplicate task IDs, unexpected fields, hidden/deleted rows, conflicting status/timestamps, unknown status or more rows than requested fail closed.

Evidence preserves each JSON response's SHA-256 and retrieval time, exact subject/account/list/connection/admission, list metadata and explicit coverage. The continuation token is **never saved or used**; `coverage.continuation_reported` is a boolean only. `complete` means the provider reported no more pages for this exact filtered read, not that all Google Tasks or assignments are known. A reported continuation produces `complete=false`, `partial_reason=additional-page-reported`, explicitly partial routine receipt.

### Literal Activity only

Evidence projection: `list = {tasklist_id, etag, updated_at, title:{text,characters,truncated}}`; `tasks[] = {task_id,etag,title,notes,status,updated_at,parent_task_id,due_date,completed_at}`. Title previews cap at 512 characters (provider max 1024); notes preview caps at 2000 (provider max 8192) with explicit full count and truncation; absent notes/date/parent/completion remain null, never inferred. Notes may contain newlines and malicious-looking markup or commands. Display them as literal text only in authenticated Activity, not HTML, model history, durable personal memories, alias/recipient authority or tool calls. No link opening, checklist navigation, parent fetching or task data import. The routine receipt uses only verified counts and exact coverage, not task/list titles, notes, due dates, IDs or provider token. No task is created, completed, moved, deleted, added to local reminders or sent.

## Host admission and remaining setup

`GoogleTasksConnectionStore(directory,key,current_epoch=...,on_change=...,clock=...)` extends the existing protected independent read-grant lifecycle. Its closed host credential record is `{subject,scopes,tasklist_ids,access_token,expires_at}` with exact scopes/IDs and finite expiry, encrypted outside Git; no refresh token. It is not a token-pasting/import interface. Peer grants are not rebound or revoked by independent Tasks removal. Production requires a separately approved Tasks desktop OAuth profile/client/consent, `google_tasks` config and independent `VANCE_GOOGLE_TASKS_*ENCRYPTION_KEY`/`google-tasks` state directory, verified account subject, owner-selected exact list IDs and metadata-only confirmation/recheck before publication.

Opaque list IDs are not normally memorable. The explicit [`-PickTaskLists` owner-local setup](google-tasks-owner-setup.md) uses one separately reviewed bounded metadata page from [tasklists.list](https://developers.google.com/workspace/tasks/reference/rest/v1/tasklists/list), shows transient literal list titles and exact IDs and requires explicit selection/reverification. Do not publish an alias, search on routine runtime reads or enable a hidden fallback. The `-TaskListId` exact alternative remains available. Actual provider access and consent are separate from fixture evidence and must obey the existing $0 budget.

## Integration hooks

| Hook | Contract |
|---|---|
| Registry | `NAMESPACE`, `PROVIDER`, `CAPABILITIES`, app ID `tasks`, `METADATA`, `TASKS_LIST` |
| Connector | `GoogleTasksConnector(account_id,subject,revision,account_epoch,load_grant,*,session=None,clock,monotonic)` |
| Grant | `GoogleTasksGrant.tasklist_ids` exact tuple; `GoogleTasksConnectionStore` |
| Literal proof | `google_tasks_plan.exact_arguments`, `canonical_arguments`, `mask_literals`, `matches_admitted`, `receipt_matches`, `CLARIFY`, `NOT_ADMITTED`, `details_reply` |
| Receipt | `render_tasks_receipt(operation,args,evidence,profile=...)`, rechecks complete shape/coverage; plan hook rechecks exact current grant and list |
| Privacy | Existing generic provider-specific admission fencing, deletion/revocation and offline/private context exclusions must cover all retrieved content; never use names/notes in reasoner |

## Focused fixture evidence

12 focused tests (9 provider/plan, 3 protected grant), real disposable HTTP mapped only to official fixed destinations, synthetic OIDC subject and token, real protected store. Tests exercise exact encoded list ID and field/filter GETs; no task fields in metadata path; bounded page, partial/empty results, exact date-only due projection, literal/truncated notes, receipt tampering, input/permission/grant/identity rejection before and after HTTP, list metadata drift, wrong status/hidden/deleted/assigned/unrequested fields, overlimit/duplicate rows, redirect/rate-limit/no retry, revocation mid-read, encrypted grants and independent Contacts peer. No live provider calls or money.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_google_tasks_provider test_pilot_google_tasks_connection -q
.\.venv\Scripts\ruff.exe check prototype/imperium/pilot/google_tasks_provider.py prototype/imperium/pilot/google_tasks_connection.py prototype/imperium/pilot/google_tasks_plan.py prototype/tests/test_pilot_google_tasks_provider.py prototype/tests/test_pilot_google_tasks_connection.py
.\.venv\Scripts\mypy.exe prototype/imperium/pilot/google_tasks_provider.py prototype/imperium/pilot/google_tasks_connection.py prototype/imperium/pilot/google_tasks_plan.py
```

## Actual Studio evidence (2026-11-28)

Run `ops/test_voice_studio_google_tasks.py` with the existing local browser fixture environment. The actual Chromium report at `.vance/studio-google-tasks-browser-20261128-1/report.json` is complete: nine synthetic peer grants, no preapproval GET, exactly five shape-checked fixture GETs, literal notes, date-only display and partial coverage, no continuation retained in SQLite or sidecars, no raw model input or routine reply, no reminder/import, Company/offline isolation, exact revoke and peer preservation on rejoin. Strict owned browser closure recorded 42 descendants and zero remaining, acknowledged graceful close (no forced termination). Seven screenshots are local evidence. This is not live Google consent or data.
