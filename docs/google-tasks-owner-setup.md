# Owner-local Google Tasks setup and bounded list picker

The runtime's Google Tasks contract only reads exact previously admitted task list IDs. This separate setup boundary obtains the owner's own explicit, read-only Google consent and publishes only reviewed exact IDs. It does not open a task page, import tasks into VANCE, authorize task writes, or give the assistant a general list discovery tool.

## Preconditions

- A separately configured approved Google Tasks **installed desktop** OAuth client, Google Tasks API, and owner-authorized scope. The exact consent set is `openid`, `https://www.googleapis.com/auth/userinfo.email`, `https://www.googleapis.com/auth/tasks.readonly` ([official Tasks scopes](https://developers.google.com/workspace/tasks/auth)). The OAuth scope reaches the owner's lists, while VANCE's local grant narrows subsequent read permission to explicitly admitted IDs. Reject unexpected scopes or write permission. No refresh token, automatic reconnection or paid access.
- Private `google_tasks` config: `enabled: true`, `operations` containing the selected nonempty subset of `tasks.tasklist.get` and `tasks.tasks.list`, a `client_secrets_file` absolute path outside the checkout, and independent `encryption_key_env` matching `VANCE_GOOGLE_TASKS_*ENCRYPTION_KEY`. Never reuse another Google configured client path. Tasks, Contacts and Sheets local setup paths all refuse symmetric reuse of their configured client file paths; a different pathname alone does not prove two files have different client IDs. Use an actual separately configured owner-approved client.
- Existing enabled/provisioned verified owner account and its `pilot.sqlite3`; stop the owner worker/Studio so the existing runtime lock is free. Separate protected directory `google-tasks` and key. Only explicit `-InitializeEncryptionKey` on empty state with no existing key generates a new independent Fernet key via established Windows CurrentUser DPAPI. It never overwrites existing protected credentials or state.
- Use a private interactive terminal without transcript logging. Never paste OAuth tokens/codes or client credentials into the assistant. Owner completes Google authentication personally; no automated consent, new cloud project or spending.

## Run one of two modes

If exact list IDs are already known, use a private terminal (example IDs are synthetic):

```powershell
.\ops\vance-google-tasks-setup.ps1 -Account 'fixture-owner' `
  -TaskListId @('AbCd-TaskList_42==') -ExpectedEmail 'fixture@example.test' `
  -Config 'C:\private\vance-owner.json'
```

If IDs are unknown, select the alternate one-time metadata-only picker:

```powershell
.\ops\vance-google-tasks-setup.ps1 -Account 'fixture-owner' `
  -PickTaskLists -ExpectedEmail 'fixture@example.test' `
  -Config 'C:\private\vance-owner.json'
```

The modes are mutually exclusive. Add `-ReplaceExisting` only to deliberately replace an existing connected, expired or owner-epoch-stale Tasks authorization. The launcher starts the explicit local Python setup in a minimal child environment with only its named DPAPI key, not peer keys. The separate closed desktop PKCE module recognizes only the `sheets`, `contacts` and `tasks` profiles; each has a fixed scope set, callback/completion path and immutable one-use exchange proof. Existing Sheets default/API is unchanged. Tasks uses `/tasks/oauth/callback`, exact state and S256 verifier, fixed provider endpoints, online consent and exact returned scopes; the wrong profile cannot exchange another profile's proof.

1. `READ ONLY` initial review displays the intended owner, email, scopes, configured operations, exact IDs or explicit picker mode and replacement status. This is the sole provider consent flow.
2. Direct mode verifies fixed UserInfo and exact list metadata of all reviewed IDs. Picker mode first checks verified email and stable Google subject (prior connected subject if replacing), then requires separate `LIST READ ONLY` confirmation before one exact [tasklists.list](https://developers.google.com/workspace/tasks/reference/rest/v1/tasklists/list) GET. The catalogue requests `maxResults=20` and `fields=kind,etag,nextPageToken,items(kind,id,etag,title,updated)` only, no list contents. Fixed UserInfo before/after rechecks the same principal. No page token is followed or retained. If additional results are reported, the catalogue is labeled partial; no exhaustive account-wide claim. The picker presents only transient literal list titles (bounded previews) and exact IDs, not task titles/notes. The owner selects exact row numbers; there is no auto-selection, even for one result. No matches, invalid choice, expired consent, changed context, or cancellation aborts.
3. Selected exact IDs undergo independent [tasklists.get](https://developers.google.com/workspace/tasks/reference/rest/v1/tasklists/get) checks bracketed by UserInfo. Each metadata fingerprint must match its selected picker snapshot (full metadata including any title beyond the preview). Before publication, `CONNECT` explicitly reviews selected exact list metadata, verified identity and expiry. Recheck all exact metadata and the same principal inside the original review deadline; changed metadata/identity/context aborts. Only then publish a bounded protected CAS grant over exact opaque IDs. Dynamic `@default`, names, URLs and arbitrary paths are never accepted as runtime pins.
4. Token and selected IDs are the only durable provider admission data, encrypted in the separately protected grant. No catalogue title, unselected ID, continuation token, raw task content, model prompt, query or provider secret in routine status. A cancelled local setup may leave separate remote Google consent; inspect Google account security before retrying. Local grant removal and provider-side revocation are distinct operations.

The worker lock, owner route/global epoch, provider-specific admission epoch, manager/journal revision and exact prior principal are checked throughout. Finite verification/review deadlines and expiry checks prevent late selection/publication. No redirect, retry or refresh. The setup's success proves identity and metadata only, not actual task-page retrieval, handset delivery or a live authorization by itself.

## Fixture gates

`test_pilot_google_tasks_setup.py` uses disposable loopback OAuth callback/POST and fixed Google Tasks/UserInfo HTTP mapping; exact 6-GET direct path and 10-GET one-list picker path (one consent seam), protected grant publication, no task-page calls, wrong profile/scopes, catalog bound/partial/malformed/duplicate rows, no implicit selection, changed metadata/principal/context, review expiry, replacement and peer-client path refusal. `ops/test_vance_google_tasks_setup_launcher.py` covers copied Windows DPAPI wrappers only, exact/picker alternatives, minimal environment and refusal to initialize an existing key/state, plus reverse same-client refusal in existing Sheets and Contacts wrappers. No actual account, credential, provider call, public ingress or spend. Shared runtime registration and actual owner consent remain required before live use.

Verified 2026-11-28: **84/84** combined focused Google Tasks/Contacts/Sheets provider, connection, consent, setup, picker and copied launcher regression methods passed in 46.637 seconds (29 Tasks, 40 Contacts, 15 Sheets). The isolated draft also passed 58 source and 6 Windows-launcher tests before application. Ruff format/check and mypy on the four affected setup/consent sources passed. All network calls were disposable local fixtures; no actual provider or owner authorization evidence.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_google_tasks_provider test_pilot_google_tasks_connection test_pilot_google_tasks_setup test_vance_google_tasks_setup_launcher -q
```
