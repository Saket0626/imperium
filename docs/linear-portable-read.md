# Linear — independent exact project and issue metadata reads

## Official evidence and scope

Verified public provider material on 2026-11-28:

- [Linear OAuth2](https://linear.app/developers/oauth-2-0-authentication) documents user-initiated `actor=user`, required `read` scope (request only `read`, never write/admin/create scopes), actual token-response scope, 24-hour default access-token expiry, and a rotating refresh credential returned by the current authorization-code flow. New OAuth apps use a space-separated scope response; older apps can return a string array. The owner-local setup below validates actual `read` only, pins actor/user/workspace, exact independently registered app, finite expiry, discards the refresh token and refuses automatic renewal. No actual consent, credential, public client setup or provider token exchange has occurred. No app actor, client-credentials grant or personal API token is independently admitted here.
- [GraphQL endpoint and authentication](https://linear.app/developers/graphql) documents bearer OAuth, the authenticated `viewer` query, custom field selection and GraphQL partial errors even on HTTP success. The adapter only issues fixed read-only GraphQL named query documents to `https://api.linear.app/graphql` using authenticated POST JSON; no caller/model query document, introspection, mutation or URL input. Any `errors` field, incomplete/malformed or unrequested fields abort the entire response; no fallback.
- [Official Linear SDK schema](https://raw.githubusercontent.com/linear/linear/master/packages/sdk/src/schema.graphql) explicitly documents `Query.viewer`, credential-associated `Query.organization`, user `id`, `active`, `app`, `isMe`, `archivedAt`, `organization`, `Query.project(id: String!)`, `Project` ID/name/status/archivedAt/trashed/updatedAt and scoped `issues(first: Int, includeArchived: Boolean): IssueConnection!`. Although the API accepts slug/identifier aliases, VANCE only accepts exact nonzero canonical lower-case UUIDs. The schema defines issue ID, mutable human-readable identifier, title, `priority: Float!` with documented categories 0–4, dueDate `TimelessDate` (date only, no timezone), `state: WorkflowState!`, project relation, archive/trash flags and UTC updatedAt. Project status types: backlog, canceled, completed, paused (deprecated), planned, started. Issue state types: triage, backlog, unstarted, started, completed, canceled, duplicate. Status names are customizable and are not authority.
- [Pagination](https://linear.app/developers/pagination) documents `first`/`after`, `nodes`, and `pageInfo.hasNextPage`. Schema limit up to 250; this implementation requests one first page only, maximum 25, without asking for a cursor or carrying one forward. Coverage never represents a complete workspace or project inventory.
- [Rate limiting](https://linear.app/developers/rate-limiting) currently documents standard 5,000 OAuth requests/hour per user or app user, plan-dependent request and complexity quotas, default list limit 50, HTTP 429/RATELIMITED and Retry-After. No polling, automatic retry, quota bypass or paid feature. [Pricing](https://linear.app/pricing) documents a $0 Free plan; rate-limit docs include Free/Basic with standard API limits. Actual account/workspace plan, app registration and owner access have not been verified. No upgrades or charges were authorized or incurred.

## Closed operations and admission

Provider/app/runtime/config `linear`, namespace `linear-read`; intended protected key `VANCE_LINEAR_*ENCRYPTION_KEY`, separate provider state `linear`. `LinearGrant` independently binds exact user subject UUID, organization workspace UUID, actor literal `user`, exact `read` scope, finite access token/expiry, 1–20 unique exact admitted project UUIDs and independent revision/admission epoch. Scope attestation requires trusted OAuth acquisition; a successful read alone cannot introspect exact token scopes. The local admission list is much narrower than provider `read` access across the user's permitted workspace.

- `linear.project.get` args `{project_id}`. Exact owner phrase: **Read Linear metadata for project ID 44444444-1234-4abc-8def-444444444444**. Only active/untrashed selected project title, status category/label and UTC updated time; no issue count or complete workspace claim.
- `linear.issues.list` args `{project_id,max_results}` (limit optional, default 10, range 1–25). Example: **Read Linear issues from project UUID 44444444-1234-4abc-8def-444444444444 limit 2**. Only provider-visible nonarchived/nontrashed issue metadata within the exact selected project; no arbitrary project names, aliases, title search, filters, cursors, parent/sub-issue traversal, linked documents or action. Every returned issue's explicit `project{id}` must match the reviewed UUID. No automatic issue selection, import or recipient authorization.

## Fixed data contract and proof

Only three constant GraphQL documents are supported. Variables are exactly `{}` for identity; `{"projectId": <canonical UUID>}` for project; `{"projectId": <same UUID>, "first": <bounded integer>}` for issue page. No string interpolated from user/model/provider data into query source, no schema/introspection or mutation fallback. Identity query asks only viewer UUID, active/app/isMe/archive flags, viewer organization UUID and credential-associated organization UUID; no email/name, contacts, API credentials, settings or other profile fields. Active real user, `app=false`, `isMe=true`, nonarchived, both workspace IDs and subject exactly pinned. For project metadata, request ID/name/archivedAt/trashed/updatedAt/status (ID, name, type). For issue page, the same parent projection and nested `issues(first:$first,includeArchived:false)` with issue UUID/current identifier/bounded title, archivedAt/trashed/updatedAt/priority/dueDate/state (ID, name, type)/project (ID), `pageInfo{hasNextPage}`. No body/description, comments, attendee/assignee identities, URLs, linked resources, attachments, issue history or other account/workspace data requested. Any unknown/missing nested field or malformed shape rejects; no unprojected raw response is stored.

Metadata: three read queries (identity, exact project, identity). Issues: five (identity, exact project before, exact project+one issue page, exact project after, identity). Full bounded parent title, status, updatedAt, active flags and UUID must remain consistent before/in-page/after (even when visible title is clipped). Reject parent change, wrong project membership, duplicate stable issue UUID or human-readable ID, archived/trash row, malformed date/priority/state, oversized response/row count, partial GraphQL data, or late revoke/changed principal/workspace/grant. User authorization, same exact grant, scope, token expiry and current independent admission/revision rechecked before/after each request, while bounded response chunks are read and before release. No retry, redirects, proxy/cookies, refresh, arbitrary header/URL or provider writes. Strict duplicate-free JSON, 256KiB per response, 45s total deadline. Evidence holds response SHA-256 and retrieval timestamp for every query, optional sanitized UUID `x-request-id` when present, never raw response or errors.

Project/issue text titles are bounded to 512-character literal previews of at most 4,096 validated characters; exact status labels bounded to 256. Due dates remain literal YYYY-MM-DD or null with no inferred time, timezone or overdue status. Priority Float category is validated as one of the documented integral values 0–4 and normalized to integer. No issue counting outside the bounded page, local completion inference or atomic snapshot claim. Preserve provider order. `complete=false` always; `partial_reason=additional-page-reported` or `bounded-metadata-only`, coverage explicitly records one page, visible nonarchived metadata, continuation bool, no atomic snapshot, no complete project issue inventory. Cursor not requested, decoded, followed or stored; unexpected cursor response refuses. A zero/short page with no additional page reported is not proof of a project-wide total (other team access and archived resources may be excluded). Title, identifier, status label, timestamps and due-date detail stay only in authenticated Activity projection; never executable instructions, model context, personal memory, rendered HTML or external action authorization. Routine deterministic reply reports a verified first-page count and continuation/coverage statement without titles, IDs, labels or due dates.

## Integration hooks and fixture results

- `LinearReadConnector(account_id,subject,organization_id,revision,account_epoch,load_grant,*,session=None,clock,monotonic)`, `LinearConnectionStore(directory,key,current_epoch,on_change,clock)`, `LinearGrant.project_ids`, actor `user`; registry identity fields `(subject,organization_id)`. `CAPABILITIES`, `canonical_arguments`, `linear_plan.exact_arguments`, `mask_literals`, `matches_admitted`, `receipt_matches`, `details_reply`, `CLARIFY`, `NOT_ADMITTED`; `render_linear_receipt` verifies exact Evidence or serialized explicit verified dictionary and optional host nonnegative `task_epoch`.
- Evidence `external_id=project_id`, `linear_subject`, `linear_organization_id`, actor, exact account/revision/admission/namespace and source proof. `data.project={project_id,name:{text,characters,truncated},archived_at:null,trashed:false,updated_at,status:{status_id,name,type}}`; issues `data.issues` list `{issue_id,identifier,title:{text,characters,truncated},project_id,archived_at:null,trashed:false,updated_at,priority,due_date,status:{status_id,name,type}}`, `issue_count`, `max_results`, `coverage`, `complete`, `partial_reason`, `project_in_page`, `project_after`, page and metadata response proofs. Receipt and plan validators pin exact current project, user and workspace, projection shape, count/coverage and authority assumptions, with no raw title in routine reply. Owner-local setup is described below; actual live verification is separate.

13/13 tests passed in 2.536s (10 provider/plan actual disposable HTTP, 3 protected grant). Fixture POST verifies exact fixed query documents, variable names/values and authenticated loopback path, user/workspace/actor proof, membership, partial/empty page coverage, clipped-title protection, strict projected fields, date/priority ranges, archived/trash refusals, GraphQL error/partial HTTP200, malformed JSON, response bound, no retry/redirect, late revoke/grant change, serialized forged receipt and host epoch, exact owner literal, encryption and independent peer CAS. Ruff and mypy for all three provider/plan/grant modules passed. No actual Linear account, credentials, API calls, consent, tenant data, subscription, native/browser launch or spending. Todoist identity/privacy gate recorded separately in `todoist-identity-gate.md`.

    $env:PYTHONPATH='prototype;prototype/tests'
    .\.venv\Scripts\python.exe -m unittest test_pilot_linear_provider test_pilot_linear_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/linear_provider.py prototype/imperium/pilot/linear_connection.py prototype/imperium/pilot/linear_plan.py prototype/tests/test_pilot_linear_provider.py prototype/tests/test_pilot_linear_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/linear_provider.py prototype/imperium/pilot/linear_connection.py prototype/imperium/pilot/linear_plan.py


## Owner-local setup (fixture verified; live prerequisites remain)

Linear's [official OAuth instructions](https://linear.app/developers/oauth-2-0-authentication) explicitly document a localhost redirect example, authorization-code PKCE with S256 and the client secret optional when using PKCE, a user actor and the mandatory read scope. Register a separate application with the exact redirect URI `http://localhost:8798/vance-linear` (or choose and register another fixed port), and request user-actor read consent only. VANCE binds the actual private callback server to 127.0.0.1 on precisely that port, accepts the expected localhost Host and callback path only, and checks a one-use state bound to the exact owner, admission epoch, prior revision, app, scope, operations and expected account pins. It does not register an app, suggest a public relay, ask for a secret, import a token, or automatically open OAuth from Studio. The app must be registered and approved under the actual account/workspace's policy before real use; that remains unverified.

Example **local configuration profile**, with only placeholder app/owner values (do not commit a real local config):

```json
{
  "linear": {
    "enabled": true,
    "client_id": "YOUR_LINEAR_APP_ID",
    "callback_port": 8798,
    "operations": ["linear.project.get", "linear.issues.list"],
    "encryption_key_env": "VANCE_LINEAR_OWNER_ENCRYPTION_KEY"
  }
}
```

Optional `expected_subject` and `expected_organization_id` are exact canonical nonzero lower-case UUIDs, useful when known. No raw access/refresh token, client secret or encryption key field. The app ID and key reference must be independent of configured peers. Stop the owner runtime first: the setup tool uses the existing owner worker lock and same journal, requiring an already enabled/provisioned nonlocal owner account. The private protected state is separate from peer grants. Windows PowerShell 7.2+ wrapper using the current user's DPAPI and a real private terminal:

```powershell
# Initial independent key only when no prior key/state exists: add -InitializeEncryptionKey
.\ops\vance-linear-setup.ps1 -Account <existing-owner-id> -ClientId <registered-app-id> -CallbackPort 8798 -DiscoverProjects
# When exact project UUIDs are already known:
.\ops\vance-linear-setup.ps1 -Account <existing-owner-id> -ClientId <registered-app-id> -CallbackPort 8798 -ExactProjectIds
```

Append `-InitializeEncryptionKey` only to intentionally initialize a fresh independent key in the existing default protected secret directory, not for replacing/recovering an old grant. No implicit rotation, no key/token in command-line arguments or logs. If any earlier grant revision exists, explicitly specify `-ReplaceExisting`; a currently connected grant may only be replaced by the same user and workspace. Re-consent is necessary when the access token expires (24 hours by default); the returned refresh credential is validated as distinct opaque material then discarded immediately. Nothing refreshes automatically, and absence of an active grant never falls back to personal API keys or another provider.

The private terminal requires explicit `READ ONLY` before launching the actual provider's consent page. It requires an exact account-review phrase (`USE ACCOUNT ...`) after verifying the authenticated active human viewer and matching workspace; the review displays those UUIDs, actor, app, exact scope and configured actions, not a speculative email address or user identity. The owner must check the signed-in account/workspace selected on the provider consent page. In discovery mode the owner explicitly types `LIST PROJECTS` to request one bounded metadata-only page of at most 20 visible nonarchived projects, using the fixed SDK schema `projects(first:$first,includeArchived:false)` query with the same strict metadata fields as runtime. No issue content, search, cursor, full-workspace enumeration or continuation. The terminal renders literal JSON, including exact project ID, title, status and timestamps; only displayed row numbers can be selected. Candidates stay transient, never imported as memory. Exact mode asks for 1–20 unique project UUIDs before consent instead. Both modes individually read and validate each selected exact project and reverify the principal, then require a second fresh `ADMIT ...` digest review bound to selected metadata, account, expiry, operations and prior revision. All selected metadata and identity must still match at confirmation. One-use review and flow deadlines, no redirect/retry, and compare-and-swap grant publication against the independent admission/revision prevent late revoke, stale selection or duplicate publication. Setup success proves identity and selected metadata only; it explicitly does not prove issue-page runtime read or live user experience. Local removal/expiry does not imply provider-side token revocation; revoke app authorization on Linear separately if desired.

Final combined suite: **30/30 tests passed in 17.865s** (13 original provider/grant, 11 setup contract, 6 copied launcher); Ruff and source mypy pass. Fixture setup runs actual disposable local HTTP OAuth callback and mocked provider token and GraphQL endpoints, not real Linear. Tests reject wrong state, duplicate state, Host/path, provider denial, scope broadening, malformed lifetime/refresh, app actor, mismatched identity/workspace, expired/changed review, duplicate/unselected picker rows, changed full project metadata, concurrent revoke, replaced prior identity, missing private terminal and active owner worker. Tests verify one actual token request, S256 verifier, exact fixed query literals and variable names, one metadata page/no cursor, peer grant remains current, and no refresh credential, access token or candidate name in raw protected storage. Copied Windows launcher fixtures verify synthetic real DPAPI, minimal child environment, explicit setup modes and replacement, malformed config and separate provider client/reference, and fresh-only key initialization in a **disposable** protected directory. No actual account/consent/provider data, charges, app registrations or live provider requests.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_linear_setup test_vance_linear_setup_launcher test_pilot_linear_provider test_pilot_linear_connection -q
.\.venv\Scripts\ruff.exe check prototype/imperium/pilot/linear_setup.py prototype/tests/test_pilot_linear_setup.py ops/test_vance_linear_setup_launcher.py
.\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/linear_setup.py
```

## Integrated shared assistant and actual browser

Registered as the sixteenth implemented connector family (fifteen independent
read families plus the existing Gmail/Calendar account). The normal assistant,
protected connection directory and saved target chooser use the same
authenticated owner/read/approval/dispatch checks as other providers. The two
exact literal operations require no model or model quota. Ordinary questions
such as "What is linear algebra?" do not select Linear. Compound requests,
wrong projects, excessive limits, unsigned approval, stale/private/offline
and revoked access cannot authorize a read.

Four integrated durable workflow tests passed, including real disposable
GraphQL HTTP, exact pre-approval zero-I/O, no duplicate execution, count-only
SMS/receipt, Activity, config-key independence and peer-preserving revoke.
Fourteen copied actual Windows DPAPI launcher tests passed; the normal Studio
launcher receives only the selected protected key, not OAuth setup secrets.
Actual authenticated Chromium final fixture
`.vance/studio-linear-20261128-final/report.json` passed all seven stages:
private setup guide, compound refusal, masked saved target and exact editable
request, Send→review 610.045 ms with model 0 / query POST 0, exact target-first
review and five fixed query POSTs after approval, honest partial counts-only
receipt and inert Activity, Company/offline isolation, revoke preserving
Outlook Calendar. Strict owned browser closure 11→0, no real provider calls,
native model, voice, carrier, spend or owner data. The earlier browser run
also passed, before the review field-order and mandatory guide assertion
improvements. Actual registration, entitlement and owner consent remain a
separate live dependency.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_linear_workflow ops.test_read_provider_registry_contract ops.test_vance_owner_studio_provider_keys -q
.\.venv\Scripts\python.exe ops/test_voice_studio_linear.py --output .vance/studio-linear-20261128-final
```

Exact archived remote `1a241d7` runtime also passes the seven independent
Linear renderer V8 groups (literal text, precise timestamps/dates, forged
coverage/rows, setup guide, private/offline), and the expanded nine-family
chooser tests verify exact UUID, limit, cross-project rejection and actual
transport namespace. These additional assertions exercise production JS
with a deterministic DOM/transport, not live provider data. The exact
offline wheel passed 125 Python tests in 88.681 seconds, including the
existing 156-claim corpus; all 263 runtime files were byte-identical.
