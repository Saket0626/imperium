# Asana — independent exact project and bounded task metadata reads

## Official evidence and free-tier gate

Verified public provider documentation on 2026-11-28:

- [OAuth and token introspection](https://developers.asana.com/docs/oauth) documents resource-level scopes, requesting an explicit subset, authorization-code PKCE, a one-hour OAuth bearer lifetime and fixed token introspection at POST https://app.asana.com/-/token_info. Introspection returns active state, lifetime, expiry, scope and OAuth client ID; the client ID is only present for OAuth access/refresh tokens, while personal/service tokens can also be bearer. Require actual active bearer with exact dedicated client and exact three read scopes before **and after** reads. Never accept personal tokens, service tokens, Full permissions, write/delete scopes or refresh credentials as access tokens.
- [Get user](https://developers.asana.com/reference/getuser) requires users:read and accepts me for the authenticated identity; workspaces are the organizations/workspaces the user accesses. [Field options](https://developers.asana.com/docs/inputoutput-options) and OAuth docs permit narrow nested compact GID/resource type projections without extra scopes for unrelated fields. Only stable user GID, resource type and workspace membership IDs are requested. No name, email, photo or profile information.
- [Exact project](https://developers.asana.com/reference/getproject) requires projects:read; [project schema](https://developers.asana.com/reference/projects) describes globally unique string GID, workspace association, archived flag, due date and last modification. No task-inventory consistency is implied by project modification time.
- [Project tasks](https://developers.asana.com/reference/gettasksforproject) requires tasks:read and supports limit 1–100, offset omitted for first page. [Task schema](https://developers.asana.com/reference/tasks) documents project membership arrays, workspace association, name, completed, due_on and modified_at; tasks may belong to multiple projects. [Pagination](https://developers.asana.com/docs/pagination) provides nullable next_page metadata with temporary offset, path and URI. No continuation is requested or retained.
- [Free pricing](https://asana.com/pricing) currently documents Personal at $0 and unlimited personal tasks/projects. [Rate limits](https://developers.asana.com/docs/rate-limits) explicitly document 150 requests per minute per token on free domains. The adapter uses fixed five- or seven-call read sequences, no polling/retry/quota bypass, premium features or subscription. Actual account tier, app registration, workspace permission and consent remain unverified.

## Contract and exact admission

Provider/app/runtime/config proposed asana; namespace asana-read; independent protected key VANCE_ASANA_*ENCRYPTION_KEY and state asana. AsanaGrant independently binds exact authenticated user subject GID, selected workspace GID, dedicated OAuth client GID, exact scopes users:read + projects:read + tasks:read, 1–20 unique admitted exact project GIDs, finite access token/expiry, independent revision/admission. GIDs are canonical nonzero decimal strings of 1–64 digits. No numeric coercion, URL, alias, project title matching, search, arbitrary path, model filter, automatic project import or credential fallback. The owner must have actually consented to the exact app and selected projects; runtime introspection verifies token/app/scope but cannot establish owner consent by itself. The API scope is wider than the independent local allowlist.

- asana.project.get with {project_id}. Example: Read Asana metadata for project ID 4444444444444444. Exact nonarchived project only; metadata title, workspace, due_on date only, modification UTC.
- asana.tasks.list with {project_id,max_results}; default 10, allowed 1–25. Example: Read Asana tasks from project GID 4444444444444444 limit 2. One first provider page of exact project task metadata only: task stable ID/title, explicit selected project membership, workspace, completed boolean, due_on date only, modification UTC. A null date-only field does not prove absence of a due time or a deadline; due_at is deliberately not requested. No notes, descriptions, assignments, member/recipient details, comments, links, files, subtasks, custom fields or writes.

## Fixed provider data and receipts

Five requests for metadata: POST fixed token-info with form token only, GET /api/1.0/users/me opt_fields exact IDs/types, GET /api/1.0/projects/{admitted_GID} exact opted metadata fields, repeat user identity, repeat token introspection. Seven for tasks: token, identity, exact project before, GET /api/1.0/projects/{same_GID}/tasks with fixed opt_fields and reviewed limit, exact project after, identity, token. Every request is authenticated by only the exact independent grant, no arbitrary endpoints/headers, no redirects, credentials in URL, retries, proxy, cookies or refresh. Authorization, exact same protected grant, expiry, scope, admission, revision and deadline are rechecked before requests, while bounded response chunks are read, and before release. Introspection rejects absent client ID, wrong client, refresh/nonbearer, revoked/expired, non-exact scopes, noninteger or non-one-hour lifetime, inconsistent reported expiry and local grant expiry. Strict duplicate-free JSON, no error/partial payload or unrequested nested fields, 256KiB/response, 45s total. Source proof carries only SHA-256 response digest and retrieved_at timestamp, not raw token info, headers, response body, or error text.

Every selected project/task must match explicit workspace GID; identity must explicitly include admitted workspace; each task's compact project ID array must explicitly include reviewed project. Other workspace/project IDs required for membership checking exist only transiently; they are never projected or stored. Relation lists >200, duplicates, wrong type, or malformed rows reject whole read. Archived projects never admitted. Parent before/after full bounded title/date/updated metadata must match, including any clipped title tail. Project modifications do not reflect all association changes, and the provider read is not a complete/atomic snapshot. Multiple project membership does not authorize access to another project.

Task page projects only provider-returned order, at most requested count, unique stable task IDs, literal boolean completion, date-only due_on or null and UTC modification. Partial coverage always, independent of next_page; a nonnull valid-shaped next_page yields continuation_reported=true while discarding opaque offset/path/URI, never following, building or persisting a cursor. No automatic search or complete-project task count. Source receipts record exact account, subject, workspace, OAuth client, grant revision/admission, exact project, verified fixed source proofs, strict output shapes. Content is untrusted Activity-only data, never model context, authority, recipient selection, memory or rendered HTML. Routine deterministic reply reports the bounded count and coverage without title strings, IDs or dates.

## Integration and evidence

AsanaReadConnector(account_id, subject, workspace_id, client_id, revision, account_epoch, load_grant, *, session=None, clock, monotonic); AsanaConnectionStore(directory,key,current_epoch,on_change,clock); AsanaGrant.project_ids. Protected fields exactly subject,workspace_id,client_id,scopes,project_ids,access_token,expires_at. Registry identity fields (subject,workspace_id,client_id); CAPABILITIES, canonical_arguments, asana_plan.exact_arguments, mask_literals, matches_admitted, receipt_matches, details_reply, CLARIFY, NOT_ADMITTED, render_asana_receipt accepts exact serialized Evidence and optional host task_epoch.

Evidence external_id=project_id; data.asana_subject, asana_workspace_id, asana_client_id, account_id/grant_namespace/connection_revision/admission_epoch/account_epoch, source/untrusted_content, token_before/after, identity_before/after, project_before_response, project={project_id,workspace_id,name:{text,characters,truncated},archived:false,due_date,updated_at}, task_metadata_retrieved. For tasks add tasks list {task_id,title:{text,characters,truncated},project_id,workspace_id,completed,due_date,updated_at}, task_count, max_results, coverage, complete=false, partial_reason, project_after, page_response and project_after_response. All labels validated at max4096 characters, clipped to 512-character literal previews. Other membership and continuation IDs dropped; no raw token or description, links, assignees, recipient authority or auto import.

12/12 tests passed in 1.997s (9 actual disposable provider HTTP/plan, 3 protected grant). Actual method/path/headers/parameter assertions for OAuth introspection and exact GETs, client/expiry/scope proof pre/post, wrong app/workspace/project, project drift, explicit multi-project membership, partial/empty page, no follow, no raw other IDs/offsets, malformed rows/response, rate limit/redirect/no retry, authority revocation and late grant change, exact literal review, strict evidence serialization and independent peer CAS/encryption. Ruff and three-module mypy pass. No live credentials, provider calls, consent, browser, app registration or spending. Isolated provider-source tests; owner-local setup fixtures described below.

    $env:PYTHONPATH='prototype;prototype/tests'
    .\.venv\Scripts\python.exe -m unittest test_pilot_asana_provider test_pilot_asana_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/asana_provider.py prototype/imperium/pilot/asana_plan.py prototype/imperium/pilot/asana_connection.py prototype/tests/test_pilot_asana_provider.py prototype/tests/test_pilot_asana_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/asana_provider.py prototype/imperium/pilot/asana_plan.py prototype/imperium/pilot/asana_connection.py

## Private desktop authorization: official callback evidence and remaining live gate

The current general [OAuth documentation](https://developers.asana.com/docs/oauth) contains both a secure HTTPS-registration paragraph and explicit S256 PKCE requirements for localhost/127.0.0.1 or native redirects. Its authorization-code exchange documents the client secret as required. Current first-party [coding-client registration guide](https://developers.asana.com/docs/connecting-mcp-clients-to-asanas-v2-server) explicitly instructs registered fixed HTTP loopback OAuth callbacks in the developer console, including http://localhost:3334/oauth/callback for several local clients. A current [Asana developer PKCE announcement](https://forum.asana.com/t/upcoming-pkce-required-for-oauth-flows-with-localhost-redirect-urls/1162219) dated November 20, 2026 explicitly addresses local production apps and testing whitelists, with S256 mandatory beginning December 7, 2026. This newer evidence supersedes relying on a generic HTTPS paragraph alone; it does not prove that the owner's actual standalone REST app registration is approved. Historical [April support discussion](https://forum.asana.com/t/cannot-connect-asana-mcp-to-claude-code-cli-oauth-redirect-uri-rejected/1136057) reported an earlier localhost limitation. We do not assume arbitrary ports, dynamic registration, public relay, out-of-band codes or automatic exceptions.

The fixture-verified setup therefore accepts ONLY the exact documented registered fixed callback http://localhost:3334/oauth/callback; the real dedicated REST app must register that exact URL successfully before use. If its actual registration or consent rejects it, stop rather than using a PAT, broad permissions, MCP credentials, another redirect or an untrusted TLS bypass. VANCE binds exclusive 127.0.0.1 port 3334; exact localhost Host/path and one-use HMAC-bound state, S256 verifier and callback expiry. Provider consent is owner-initiated in their normal browser. The app secret is **not** a public desktop client credential: use an individual owner-registered application and its separately protected secret, not a distributed shared secret. No real app registration, actual callback acceptance, credential or owner consent has been verified here.

Example local-only configuration profile (placeholder values, never commit a real owner profile):

    "asana": {
      "enabled": true,
      "client_id": "3333333333333333",
      "callback_port": 3334,
      "expected_workspace_id": "2222222222222222",
      "operations": ["asana.project.get", "asana.tasks.list"],
      "encryption_key_env": "VANCE_ASANA_OWNER_ENCRYPTION_KEY",
      "oauth_client_secret_env": "VANCE_ASANA_OWNER_CLIENT_SECRET"
    }

Replace example GIDs with the actual independently registered Asana application client GID and exact selected workspace GID. Optional expected_subject pins an exact already-known user GID. The workspace GID is required before sign-in; no arbitrary workspace scan or automatic account choice. Only a separate, reviewed app with exact three read scopes. No raw token, refresh token, app secret, or encryption key in configuration. Avoid app/key/secret references reused by peers.

On Windows PowerShell 7.2+, first save the dedicated app client secret using the existing CurrentUser DPAPI helper **interactively in the private local terminal**, not chat, command-line text or a browser token form. It prompts securely:

    .\ops\vance-provider-secrets.ps1 -Name VANCE_ASANA_OWNER_CLIENT_SECRET

The helper stores in the existing user-protected default directory. The setup launcher reads the dedicated DPAPI file, refuses caller environment fallback for the app secret, validates independent key/reference and minimal child environment. It passes only its setup-specific client secret and independent encryption key to the private setup child. The child removes the app secret from its environment **before** spawning the real browser, keeps it in private process memory only until a single authorization-code exchange, never returns/logs/persists it and never uses it in runtime provider reads. No refresh token is retained. Normal owner Studio only needs its independent grant key, not the Asana client secret.

Stop the owner runtime before setup (existing journal worker lock). After exact registration and secret provisioning, the private launcher path is:

    .\ops\vance-asana-setup.ps1 -Account <existing-owner-id> -ClientId <registered-app-GID> -CallbackPort 3334 -DiscoverProjects

If exact project GIDs are already known, replace -DiscoverProjects with -ExactProjectIds. Add -InitializeEncryptionKey only to generate a new dedicated key in the existing protected default directory when no key/state exists. Add -ReplaceExisting explicitly for any prior grant revision; connected replacements cannot rebind client, subject or workspace. The launcher fails closed if the port is unavailable, missing key/secret, no owner DB, invalid config, active worker, incorrect scopes, unavailable provider, or any other proof failure. No automatic retry or alternate callback.

The private terminal requires READ ONLY before browser sign-in. The code exchange token response may contain the user GID, old numeric ID, name/email and rotating refresh material. Only stable exact user GID, short-lived access token and finite conservative expiry survive parsing; unrelated identity text and refresh material are discarded. Actual token-info proves exact app/client, scope, active bearer and lifetime. GET /users/me with exact narrow fields confirms the same user GID and membership in the preconfigured workspace. The terminal presents an exact account/workspace digest review and requires USE ACCOUNT ... before any project metadata. Discovery explicitly requests LIST PROJECTS; one bounded page of <=20 nonarchived project metadata in the selected workspace, exact opts and no continuation, no task data. Only displayed exact row IDs are selectable. Other provider membership IDs/opaque cursors and private names/email from token response are never persisted or surfaced. Exact mode asks for 1–20 known project GIDs before consent. Both modes GET each exact project and bracket with fresh identity + introspection, display the exact digest/data/ops/expiry review, require ADMIT ..., reread all full metadata and principal, and CAS publish only the selected project grant. A successful setup receipt proves exact identity and admitted metadata, not a live task page. Re-consent after expiry (normally one hour); no automatic refresh or reconnect. Local removal doesn't revoke the actual Asana app; revoke there separately if desired.

Owner-local setup evidence: 13/13 tests passed (12 in combined 31/31 suite, 25.870s, plus separately verified actual occupied callback port refusal, 0.110s), including actual disposable loopback callback/token/introspection/metadata HTTP, S256, exact form/secret only on one exchange, wrong Host/path/state/denial, actual callback port collision before browser/token, strict OAuth response and exact user/workspace/app/scope/expiry, one bounded picker page, no task read/cursor/private profile persistence, duplicate/unselected project refusal, metadata drift, one-use review, expiry/revoke race, explicit same-identity replacement, active worker/private-terminal gates, and actual terminal fixture verifying the app secret was removed from Python environment before simulated browser launch. Copied 7/7 Windows launcher fixtures use genuine synthetic CurrentUser DPAPI for both independent secret and key, never touch real protected directories, reject missing/malformed/reused/parent-process secret, verify fresh-only key and reject bad config; stub child receives exact values/arguments only. All source remains fixture-only. No live provider credentials, account, public ingress, sign-in, registration, spending or actual Asana app consent.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_asana_setup test_vance_asana_setup_launcher test_pilot_asana_provider test_pilot_asana_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/asana_setup.py prototype/tests/test_pilot_asana_setup.py ops/test_vance_asana_setup_launcher.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/asana_setup.py

## Shared assistant integration

The seventeenth implemented connector family now uses the same protected owner
approval/execution/activity flow as Linear. Two exact read operations compile
only from current authenticated owner literals, with no model reservation or
provider I/O before separate approval. Ordinary yoga questions, compound
requests, wrong projects and invalid limits do not become actions. User and
workspace IDs, OAuth client, exact scopes and current token lifetime are
rechecked at dispatch. The normal Studio launcher receives only the selected
read encryption key, never the separate setup client secret.

Four integrated workflow tests passed; the related 43-test source run and
15 actual copied Windows DPAPI normal-launcher tests passed. Setup isolation
passed the independent 32 focused tests recorded above. The seven independent
Asana renderer V8 groups and ten-family saved target chooser tests also pass,
including forged workspace/project IDs/date/coverage/rows and no active
markup, actual protocol binding, and scoped refusal.

Actual authenticated Chromium `.vance/studio-asana-20261128/report.json`
passed seven stages: conditional private setup guide and exact local callback,
compound refusal, masked exact editable chooser, Send→review 610.735 ms
model0/request0; two OAuth introspection POSTs plus five fixed metadata GETs
only after explicit review, counts-only partial receipt, literal inert
Activity, Company/offline and revoke preserving Linear. No cursor or private
titles in ordinary/model reply. Strict browser closure 11→0. The fixture
server emitted harmless handshake EOF diagnostics during owned room probing;
all exact application stages and closure succeeded. No real provider calls,
actual consent, carrier, microphone or spend. Actual dedicated callback
registration and owner consent remain conditional, not verified.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_asana_workflow ops.test_read_provider_registry_contract ops.test_vance_owner_studio_provider_keys -q
.\.venv\Scripts\python.exe ops/test_voice_studio_asana.py --output .vance/studio-asana-20261128
```
