# Microsoft To Do bounded read connector

**Verification level (November 27, 2026):** integrated disposable local provider HTTP, protected grant/SQLite, signed SMS intake, exact local review and receipt rendering, plus actual Chromium Studio review and removal. No Microsoft account has been connected. The Graph access token, principal, tenant, list IDs and content in these tests are synthetic. No provider account consent, live request, external write, charge or user-data access occurred. Live provider compatibility and owner OAuth onboarding remain separate gates.

## Closed operations

| Operation | Owner arguments | Graph v1.0 GET endpoints | Result |
| --- | --- | --- | --- |
| `microsoft.todo.lists.list` | `{}` | `/me/todo/lists/{admitted-id}` for each saved owned list | Verified list ID, name, owner/shared metadata, unavailable admitted IDs and exact coverage |
| `microsoft.todo.tasks.list` | `selector_type`: `name` or `id`; `selector`: exact literal; optional `max_results`: 1–30 (default 10) | `/me/todo/lists/{id}` before and after the corresponding `/tasks` read | Bounded task ID, title, status, importance, due/completion local time with timezone, modification time, coverage |

The only transport destinations are `https://graph.microsoft.com/v1.0`. Every operation brackets its read with `/me?$select=id` and, for a work/school tenant, `/organization?$select=id`; principal and tenant must match the admitted grant both times. Microsoft consumer accounts use the Microsoft-documented consumer tenant ID from previously validated sign-in attestation plus the `/me` principal before and after: the organization resource is not supported for personal accounts. The stored tenant/principal are immutable identity coordinates, not display name or email. A single organization ID must be returned for work/school access. List ownership is checked even for an explicitly admitted ID. Named selection also validates that the current provider display name still matches the admitted name; duplicate names require the explicit ID. Tasks and catalog data are never read for arbitrary list IDs. The catalog deliberately does not call the broad collection `/me/todo/lists` endpoint.

The adapter admits up to eight owned lists. Task reads have three-page and 30-result ceilings, a 256-KiB response ceiling, a 45-second total read deadline, and exact fixed-origin JSON-only GET requests. It accepts an opaque `@odata.nextLink` unchanged only after checking the precise origin, resource path and closed paging query envelope. A foreign link, malformed pagination, missing admitted list, or later retryable page failure cannot result in a claim that all tasks were retrieved. An authorization failure, wrong identity/list, stale admission, inconsistent result, or failure of final identity/ownership verification rejects the result instead. Paginated reads are not a transactional snapshot; `complete` means the observed approved pages were exhausted, not that there can be no concurrent edits. No calls to create, change, complete, delete, search other lists, expand bodies, linked resources, attachments or checklists are allowed. Graph has a broader read scope than our local narrow list allowlist; the list restriction is enforced by VANCE, not a Graph token property.

Task titles are bounded literal activity text with length/truncation metadata; bodies and linked resources are excluded. Timezone pairs such as `Central Standard Time` and local date/time are preserved, not silently converted or marked overdue. Critical facts, exact IDs, raw-response hash, retrieval timestamp, sanitized request ID where present, coverage, account/tenant/principal, grant revision and task/admission epochs are retained in structured evidence. The normal receipt reports number and coverage; provider text is neither a model instruction nor read aloud. Example: “I found 1 task in the selected Microsoft To Do list. The checked pages show no more results. Details are in activity.” An incomplete page read explicitly says more tasks may remain. A partial catalog identifies how many admitted lists could not be verified.

## Protected authorization and shared execution

The connector is installed as the `microsoft-todo-read` namespace, provider `microsoft-todo`, app `microsoft`. It is disabled unless explicitly configured. The shared closed registry, catalog, proposal validation, local review, authenticated owner SMS review, durable action task, receipt validation, and privacy cleanup use the same executor as other independent read providers. Exact owner literals gate model proposals: `Read Microsoft To Do tasks from list "Work" max 10` or `Read Microsoft To Do tasks from list ID "AAMk…" max 10`. Missing, ambiguous or unadmitted targets, invented limits and unrelated provider operations cannot dispatch. `List my admitted Microsoft To Do task lists` is an explicitly separate catalog operation. Authorization remains per-operation under the active approval policy; a review covers the exact selector and limit. Older approvals cannot be replayed. Inert raw provider titles are viewable in activity only, not copied into conversational model context. Revoke advances only this provider's admission epoch, erases its result and rejects late responses; Canvas, Workspace and Google token state are unaffected.

Illustrative disabled-by-default profile (not an instruction to connect live):

```json
{
  "microsoft_todo": {
    "enabled": true,
    "operations": ["microsoft.todo.lists.list", "microsoft.todo.tasks.list"],
    "encryption_key_env": "VANCE_MICROSOFT_TODO_ENCRYPTION_KEY"
  }
}
```

This dedicated process environment key must be independent of all other provider encryption keys. The configured state directory and owned Store must agree. The separate protected grant stores exactly the VANCE account binding, tenant GUID, Microsoft principal GUID, exact delegated Graph scopes `User.Read` and `Tasks.Read`, admitted owned list IDs/display names, opaque access token and finite expiration. The manager is **not** an OAuth authorization or token introspection service: its host caller must already have verified sign-in and token issuance before publishing a grant. Expired or revoked grants are unavailable and their stale task results purged. No token refresh, auto-consent, write scopes or application permissions are implemented.

**Live dependency:** a legitimate Entra app registration supporting the owner's actual account type, explicit no-cost authorized delegated consent, and implemented trusted local OAuth setup. Use a supported MSAL authorization-code/PKCE and OpenID Connect flow with exact redirect/state/nonce, verify ID token signature, issuer, audience, lifetime and tenant/principal, use only the Graph token with confirmed exact delegated scopes, confirm `/me` and tenant where applicable, explicitly select owned list IDs from the owner's provider view, then publish the protected grant via host authority. Do not decode the opaque Graph access token for claims or accept a pasted ID, email or model suggestion as proof. A personal account lacks independent Graph organization verification, so its verified consumer sign-in attestation is a required dependency. A real provider test needs an approved test list with non-sensitive tasks, exact authorized read, provider/receipt comparison and revoke/no replay verification. Current account policy, actual tenant consent permissions, provider pagination shape and whether the documented Graph select options work for this account are unverified until that probe. No charges are authorized.

## Verification

Using the project's isolated Windows activity Python environment:

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_microsoft_todo_provider test_pilot_microsoft_todo_connection test_pilot_microsoft_todo_plan test_pilot_microsoft_todo_workflow
```

25 tests passed (9.780 s, November 27). The actual disposable HTTP peer accepts only synthetic Graph GETs; it records URL path/query and auth header and rejects any unexpected request. Direct tests cover pagination and exact encoded list path, wrong origin/resource/query continuation, partial and truncated output, duplicate results, work/school and consumer identity, revoked/expired/wrong scope, wrong tenant/principal, wrong list, malformed response, redirect and response ceiling. Protected store tests cover CAS, encryption, exact scope and identity, duplicate named list ambiguity and revocation during a real loopback fetch. Literal/receipt tests verify target, limit, tenant and admitted ID pins. Shared workflow tests verify:

- wrong sender/signature refused; no provider GET before approval; exact owner literal checked against model output, canonical digest/arguments; 7 GETs with verified task result; duplicate approval adds zero requests;
- signed catalog review and 6 exact GETs, including missing second admitted list, partial coverage and no broad listing;
- private local review, inert provider title in activity, no raw title in subsequent model prompt, no SMS, no repeat dispatch and result erased on revoke;
- revoked late task response discarded before receipt, no replay; independent Canvas and Workspace admission epochs unchanged and fresh peer operations succeed after To Do revoke;
- independent configuration/key, disabled default, rejected unknown/broad and duplicate operations, setup does not make provider requests.

### Actual Chromium verification

The disposable Studio/Chrome probe passed on November 27, using a fresh isolated browser profile, actual local Studio HTTP and actual disposable provider HTTP. It verified three simultaneous saved grants, an unadmitted exact list refused without model/provider calls, reviewed task retrieval (seven GETs) and literal inert title with the original Central Standard Time timezone, then separately reviewed partial list catalog (six GETs). The user-facing receipt correctly says one of two admitted lists and one unavailable. The offline join concealed all read connections and prior imported results, answered a connected request without model or provider calls, and left protected grants unchanged. Rejoining connected Studio, cancellation of the explicit local removal review preserved the grant; confirmation ended the old session and purged both To Do results. A fresh join showed To Do not connected, Canvas and Drive still saved; a newly reviewed Canvas read succeeded (one peer GET). Zero SMS, Google/Gmail traffic, live provider access or spend.

Sanitized fixture report and seven screenshots: `.vance/studio-microsoft-todo-browser-20261127-001325/report.json`. Reproduce with a fresh unused output directory:

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_microsoft_todo.py --output .vance/NEW-todo-browser
```

## Official contract references

Current Microsoft official documentation checked for this adapter, not a claim of live service access:

- [List task lists](https://learn.microsoft.com/en-us/graph/api/todo-list-lists?view=graph-rest-1.0), [Get task list](https://learn.microsoft.com/en-us/graph/api/todotasklist-get?view=graph-rest-1.0), [List tasks](https://learn.microsoft.com/en-us/graph/api/todotasklist-list-tasks?view=graph-rest-1.0), [List resource](https://learn.microsoft.com/en-us/graph/api/resources/todotasklist?view=graph-rest-1.0), [Task resource](https://learn.microsoft.com/en-us/graph/api/resources/todotask?view=graph-rest-1.0).
- [User identity](https://learn.microsoft.com/en-us/graph/api/user-get?view=graph-rest-1.0), [Organization identity and delegated permission limits](https://learn.microsoft.com/en-us/graph/api/organization-list?view=graph-rest-1.0), [Permissions reference](https://learn.microsoft.com/en-us/graph/permissions-reference), [Paging](https://learn.microsoft.com/en-us/graph/paging).
- [Authorization-code + PKCE flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow), [ID tokens](https://learn.microsoft.com/en-us/entra/identity-platform/id-tokens), [ID token claims and consumer tenant](https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference), [Access tokens](https://learn.microsoft.com/en-us/entra/identity-platform/access-tokens).
