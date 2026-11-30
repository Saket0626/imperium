# Microsoft Lists exact visible list metadata and selected item Title

**Status:** independent synthetic fixture-only connector, not a live account. No Microsoft consent, app registration, external provider access, SharePoint entitlement purchase, trial or other spending. This is a Microsoft Lists app surface, not general SharePoint access.

## Exact read contract

- Independently trusted work/school delegated OAuth app with **only** `User.Read` and `Sites.Read.All`, the least documented delegated read permission for these two selected Graph GETs; it is still broad across accessible SharePoint sites, so independent credential provenance and exact local allowlists are mandatory. No personal tenant, app-only, broader `Sites.ReadWrite.All`, existing OneDrive/Planner/To Do grant reuse, or permission escalation. Pin separate exact client ID, current subject, tenant, canonical global SharePoint site composite (`hostname.sharepoint.com,SPSite-guid,SPWeb-guid`), one canonical list GUID, zero to 20 known numeric item IDs with independently pinned immutable list-item unique GUIDs. Client/scope provenance comes from trusted OAuth exchange, not live introspection of these Graph read responses.
- Fixed `GET /me?$select=id` and documented singleton `GET /organization?$select=id` verify current exact user/tenant before and after. No user/organization inventory or member read. Wrong, missing or changed tenant/user prevents verification.
- Exact `GET /sites/{site-id}/lists/{list-id}` with fixed `$select=id,displayName,createdBy,createdDateTime,lastModifiedDateTime,list,sharepointIds,system,eTag`. Require exact ID and self-creator, visible `genericList`, no system facet, exact SharePointIds tenant/site-collection/web/list GUIDs; verify the raw site URL host if present but never use/visit it. Return only title and creation/modification UTC. Repeat exact read around item operation, reject any title/date/ETag/identity drift. Creation relationship and access do not establish site membership, exclusivity, legal ownership or recipient authority.
- **Separate exact selected item Title read.** Only `GET /sites/{site-id}/lists/{list-id}/items/{item-id}` with fixed base metadata `$select` and documented specific nested field `$expand=fields($select=Title)`. Require exact admitted item numeric and immutable unique GUID, matching list/site/web/tenant and self-creator, nonempty bounded literal title string, consistent creation/modification UTC and ETag if supplied, and no extra field or shape. Read selected item twice, bracket parent list and current actor/tenant, reject changed data. No arbitrary column name, list enumeration, task field/status/date inference, attachment, description, body, notes, permissions, content type or other record access. No writes.
- Both operations use authenticated normal owner Studio and a separate exact owner review each. The saved chooser offers the exact list and already independently admitted item Titles without discovering anything. The temporary results render literal text only. Generic verification audit and owner-authored review argument persist under existing local approval history, not provider fields/results/links/identities. Reasoning history masks exact IDs. Local independent disconnect erases encrypted grant and invalidates pending work without altering other account connections; not provider-side revocation. No provider payload/model ingestion.

## Setup preparation

Existing eligible Microsoft work/school account with SharePoint/Microsoft Lists entitlement, separate delegated app, exact informed scope consent and current authorized site/list access must already exist. No purchase, upgrade, trial signup, new app registration or consent was performed or authorized. The provider OAuth scope is intentionally not a claim of arbitrary SharePoint authority: the host dispatches only the fixed exact selected list/item routes.

Ignored profile shape only:

```json
{"microsoft_lists":{"enabled":true,"expected_subject":"<Entra user GUID>","tenant_id":"<work/school tenant GUID>","expected_site_id":"fixture.sharepoint.com,<SPSite-guid>,<SPWeb-guid>","expected_list_id":"<list GUID>","client_id":"<distinct OAuth app GUID>","account_context":"work-school-delegated","metadata_retention":"transient-only","encryption_key_env":"VANCE_MICROSOFT_LISTS_ENCRYPTION_KEY","operations":["microsoft-lists.list.get","microsoft-lists.item.get"]}}
```

Trusted host protected grant admission accepts exact subject/tenant/site/list/client pins, the exact scope pair, list item `item_id` and `unique_id` pairs, expiring token and expiry. No credentials in config/chat and no reusing other provider's encryption key. The chooser merely prepares exact review, never dispatches. Example:

`Read Microsoft Lists item title for list ID "55555555-5555-5555-5555-555555555555" item ID "123"`

## Official sources checked 2026-11-30

- [Get list metadata](https://learn.microsoft.com/en-us/graph/api/list-get?view=graph-rest-1.0), [list schema](https://learn.microsoft.com/en-us/graph/api/resources/list?view=graph-rest-1.0), [listInfo](https://learn.microsoft.com/en-us/graph/api/resources/listinfo?view=graph-rest-1.0).
- [Get specific listItem and selected fields](https://learn.microsoft.com/en-us/graph/api/listitem-get?view=graph-rest-1.0), [listItem schema](https://learn.microsoft.com/en-us/graph/api/resources/listitem?view=graph-rest-1.0), [SharePoint IDs](https://learn.microsoft.com/en-us/graph/api/resources/sharepointids?view=graph-rest-1.0), [site composite ID](https://learn.microsoft.com/en-us/graph/api/resources/site?view=graph-rest-1.0).
- [Current user](https://learn.microsoft.com/en-us/graph/api/user-get?view=graph-rest-1.0), [organization singleton](https://learn.microsoft.com/en-us/graph/api/organization-list?view=graph-rest-1.0), [Graph permissions](https://learn.microsoft.com/en-us/graph/permissions-reference).

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_microsoft_lists*.py' -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s ops -p test_microsoft_lists_owner_profile.py -v
.venv\Scripts\python.exe ops/test_voice_studio_microsoft_lists.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/microsoft-lists-browser-proof-new
```

## Recorded evidence

- Actual disposable loopback provider 4/4 methods passed, including wrong current user/tenant, list site/web/resource pins, hidden/system/library/other creator denial, wrong item numeric/immutable GUID, unexpected field or attachment, stale ETag, broad scope and expired/other grant denial.
- Reviewed workflow 3/3, registry 3/3, connection directory 5/5, protected launcher profile 1/1, PowerShell parser and new-file Ruff passed. The independent grant's local revoke fences pending exact work and preserves peer grant.
- Actual authenticated desktop/mobile Chromium `.vance/microsoft-lists-browser-proof-a/report.json` passed: masked saved list and saved-item choices, two separate approvals, six exact GETs for list metadata and eight exact GETs for one selected Title. No provider HTTP before review, model/live provider calls, provider data in SQL/model history/storage, arbitrary fields or links; exact literal title and creation/modification UTC in temporary panel with strict owned browser closure. Fixture-only, no actual account entitlement proven.
