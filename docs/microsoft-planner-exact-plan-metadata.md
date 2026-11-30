# Microsoft Planner exact self-created group plan metadata

**Status:** synthetic disposable HTTP and owner-local fixture only. No live Planner access, account consent, enrollment, trial signup, license purchase, app registration or public ingress. Production admission is gated on existing eligible organizational access.

## Exact bounded contract

- Independently consented trusted work/school OAuth application with **only** delegated `User.Read` and `Tasks.Read`. Pin a separate app client ID, canonical nonzero Entra user and tenant IDs, exact group container ID, and 1–20 known 28-character case-sensitive plan IDs. No personal consumer tenant, app-only/service principal or shared To Do token, and no broad `Group.Read.All`, `Tasks.ReadWrite` or application `Tasks.Read.All`. The provider scope can read other tasks, so independent trusted source provenance and the local exact allowlist are both required; no credential brokerage. Exact configured client ID is trusted exchange provenance, not a live introspection result.
- Exact current `/me?$select=id` and `/organization?$select=id` bracket reads; organization endpoint must report exactly one current matching tenant with no continuation. Current actor must equal the admitted immutable user ID. Current organization authorization may depend on the delegated directory role; no expansion of permissions if denied.
- Exact `GET /planner/plans/{plan-id}` to fixed Microsoft Graph v1.0 twice. Microsoft documents basic plans, not premium ones, through Planner REST API. Require each plan's exact ID, creator `createdBy.user.id` equal the current authenticated subject, immutable `container.type=group` and `container.containerId` matching the independently admitted group, consistent title/UTC creation time and ETag if present. No group membership/ownership inference: creator identity and API access alone do not establish current membership, exclusive access, group administrator role or lawful ownership.
- The selected Planner GET does not document a partial field selection. The narrow documented object may return container URL, creation identities and optional ETag; validate exact canonical URL if present and discard, never visit it. Reject unknown resource shape, tasks/buckets/details/people/navigation properties, other creators, container types or changed metadata. Only title and creation UTC are projected. No Planner plan list, discovery, traversal, group read, tasks/buckets/details expansion, link, contact identity or work mutation.
- Authenticated normal owner Studio and exact independent review must be current. Temporary literal display only; generic verification audit persists with no provider-derived fields or raw proof. The owner's exact review argument remains local approval history and is masked from reasoning. Local disconnect erases the separate encrypted grant and fences pending dispatch while preserving other connections; not Microsoft-side token revocation. No provider content or automatic model ingestion.

## Setup preparation

An already eligible work/school account and qualifying Microsoft 365 subscription with basic Planner access, current organization permissions, eligible distinct delegated OAuth client, explicit exact scope consent and trusted host admission are external dependencies. Microsoft Graph Planner does not expose premium plans through this endpoint. No purchase, upgrade, trial, new OAuth registration or real consent was performed or authorized. Existing Microsoft To Do scopes are identical but its grant/app is intentionally not reused.

Ignored local profile shape only:

```json
{"microsoft_planner":{"enabled":true,"expected_subject":"<current Entra object GUID>","tenant_id":"<work/school tenant GUID>","expected_group_id":"<exact group GUID>","client_id":"<distinct OAuth app GUID>","account_context":"work-school-delegated","metadata_retention":"transient-only","encryption_key_env":"VANCE_MICROSOFT_PLANNER_ENCRYPTION_KEY","operations":["planner.plan.get"]}}
```

The owner launcher uses only the separate existing protected key. The exact grant store accepts trusted subject/tenant/group/client IDs, exact scope pair, known plan IDs, expiring token, and expiry, with local CAS approval and revocation. The saved-plan chooser never dispatches by itself. Example literal request:

`Read Microsoft Planner metadata for plan ID "xqQg5FS2LkCp935s-FIFm2QAFkHM"`

## Official sources checked 2026-11-30

- [Planner REST API overview](https://learn.microsoft.com/en-us/graph/api/resources/planner-overview?view=graph-rest-1.0), [get plan](https://learn.microsoft.com/en-us/graph/api/plannerplan-get?view=graph-rest-1.0), [plan schema](https://learn.microsoft.com/en-us/graph/api/resources/plannerplan?view=graph-rest-1.0), [container schema](https://learn.microsoft.com/en-us/graph/api/resources/plannerplancontainer?view=graph-rest-1.0)
- [Current user](https://learn.microsoft.com/en-us/graph/api/user-get?view=graph-rest-1.0), [organization singleton](https://learn.microsoft.com/en-us/graph/api/organization-list?view=graph-rest-1.0), [identity set](https://learn.microsoft.com/en-us/graph/api/resources/identityset?view=graph-rest-1.0)
- [Planner licensing](https://learn.microsoft.com/en-us/planner/licensing), [Planner administration](https://learn.microsoft.com/en-us/planner/planner-for-admins)

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_microsoft_planner*.py' -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s ops -p test_microsoft_planner_owner_profile.py -v
.venv\Scripts\python.exe ops/test_voice_studio_microsoft_planner.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/microsoft-planner-browser-proof-new
```

## Recorded evidence

- Actual disposable loopback HTTP 4/4 provider methods passed, covering exact current user/tenant/group/creator/plan, no continuation, wrong or changed metadata/ETag, unselected fields, unsafe origins, expired/extra scopes and unadmitted requests denied.
- Reviewed workflow 4/4 passed, including no pre-review HTTP, independent scope/target admission, revoked-before-dispatch denial, separate To Do client ID rejection and preserved peer grant. Registry 3/3, directory 5/5, protected launcher profile 1/1, PowerShell parsing and new-file Ruff passed.
- Actual authenticated desktop/mobile Chromium `.vance/microsoft-planner-browser-proof-a/report.json` passed: six exact fixture GETs; current user, singleton organization, exact plan twice, user and organization recheck; temporary owner literal title and creation time; no provider-derived title, raw URL, actor/group/app identities in SQL, model history or browser storage; no model/live provider call; strict owned process closure. No actual Planner account or live entitlement proven.
