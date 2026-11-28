# OneDrive — exact owned-drive file/folder metadata and bounded immediate children

## Official evidence and access gate

Public Microsoft documentation verified 2026-11-28:

- [Graph permissions](https://learn.microsoft.com/en-us/graph/permissions-reference) documents Files.Read as delegated least-privilege file read for personal and work/school, without admin consent requirement in the general case. For personal accounts this scope also permits some shared files. The app requests only independent User.Read and Files.Read, never Files.Read.All, Sites.Read.All, Files.ReadWrite, application roles or broad token reuse. Scope proof comes from a future trusted separate owner OAuth acquisition (do not introspect a Graph access token client-side as if it were an ID token).
- [Get drive by ID](https://learn.microsoft.com/en-us/graph/api/drive-get?view=graph-rest-1.0) documents direct /drives/{driveId}, requiring Files.Read. The /me/drive and /users/{id}/drive routes can automatically provision a user's drive; those routes are deliberately **not used** even for setup. A preexisting exact drive ID is required. [Drive schema](https://learn.microsoft.com/en-us/graph/api/resources/drive?view=graph-rest-1.0) differentiates personal, business and documentLibrary, and defines optional owner identitySet. The adapter requires the provider-owned drive type matching the authenticated tenant and explicit matching owner user ID; no library, group or shared-drive aliases.
- [Exact driveItem metadata](https://learn.microsoft.com/en-us/graph/api/driveitem-get?view=graph-rest-1.0) and [children collection](https://learn.microsoft.com/en-us/graph/api/driveitem-list-children?view=graph-rest-1.0) document Files.Read for personal and work/school, exact /drives/{driveId}/items/{itemId} and /children, explicit $select and bounded $top. [ID addressing](https://learn.microsoft.com/en-us/graph/onedrive-addressing-driveitems) documents stable item IDs under rename/move and separates path addressing; [case sensitivity](https://learn.microsoft.com/en-us/onedrive/developer/rest-api/concepts/case-sensitivity?view=odsp-graph-online) documents case-sensitive resource IDs. No path interpretation, URL, root alias, search, delegated sharing, arbitrary navigation, traversal or continuation.
- [DriveItem fields](https://learn.microsoft.com/en-us/graph/api/resources/driveitem?view=graph-rest-1.0), [itemReference](https://learn.microsoft.com/en-us/graph/api/resources/itemreference?view=graph-rest-1.0), [file facet](https://learn.microsoft.com/en-us/graph/api/resources/file?view=graph-rest-1.0) and [shared folders](https://learn.microsoft.com/en-us/graph/api/resources/onedrive?view=graph-rest-1.0) document direct parent drive/item ID references, file/folder facets, other kinds such as packages, remoteItem for shared/remote entries, and preauthenticated download links. Project only exact own-drive nonroot file/folder metadata. Any remoteItem/package/deleted/root/non-file/folder or unexpected download URL/link/field causes whole read to fail; no partial fake success.
- [Microsoft storage FAQs](https://support.microsoft.com/en-us/onedrive/microsoft-storage-faqs) documents 5 GB free consumer storage shared across files and other services, and the Graph docs explicitly include personal permissions. No paid feature, renewal, subscription or storage use for the adapter. Actual account tier, existing drive and app/consent remain unverified. [Throttling guidance](https://learn.microsoft.com/en-us/graph/throttling) and [OneDrive guidance](https://learn.microsoft.com/en-us/onedrive/developer/rest-api/concepts/scan-guidance?view=odsp-graph-online) advise controlling request frequency; the adapter makes one bounded sequence, no polling, retries or quota bypass.

Important compatibility boundary: owner subject is the exact Microsoft Graph user ID (canonical GUID verified by the existing tenant-specific delegated OIDC setup pattern, then /me). The drive owner facet must expose that same provider-verifiable principal ID. The current [OneDrive Graph overview](https://learn.microsoft.com/en-us/graph/api/resources/onedrive?view=graph-rest-1.0) also illustrates legacy consumer identity-style hexadecimal IDs in DriveItems. An actual consumer drive may return an owner representation not equal to canonical Graph subject. We do not infer a CID/GUID alias, ownership from a display name/email, or accept a merely accessible shared drive. Such a response is honestly unsupported until a separately provider-documented, independently verified identity translation can be proven. Personal fixture checks use a matching exact actual-shape owner ID; no claim that all real consumer accounts will pass.

## Closed read contract

Provider/app/runtime/config proposed onedrive; namespace onedrive-read; protected state onedrive and VANCE_ONEDRIVE_*ENCRYPTION_KEY. OneDriveGrant binds exact owner account, canonical Microsoft user and tenant GUIDs, one exact existing drive ID, independently reviewed 1–20 exact item IDs and their file/folder kind, exact User.Read + Files.Read scopes, finite protected access token and independent revision/admission. No Drive caller URL, new drive or arbitrary ID discovery at runtime. Provider IDs are bounded opaque case-sensitive strings (1–512 ASCII alphanumeric, underscore, hyphen, literal exclamation), conservatively excluding aliases/root, colons, paths, percent escapes and URL delimiters; escaped as single exact path segments. User-utterance literal proof is fixed before existing review/permission dispatch.

- onedrive.item.get arguments {item_id}. Example: Read OneDrive item metadata for item ID 0123ExactFile. Only independently admitted exact existing file/folder, matching reviewed kind and direct owned-drive parent. No root object, file bytes, links or descendants by default.
- onedrive.folder.list arguments {item_id,max_results}, optional max default 10; range 1–25. Example: Read OneDrive children from folder ID 0123ExactFolder limit 2. Only exact separately admitted folder with one bounded first page of its immediate file/folder children; no child becomes authorized for another read or any operation. No recursion, pagination, search, share link, content or write.

## Fixed provider calls and projection

Metadata: authenticated GET /me?$select=id and (work/school only) /organization?$select=id, exact GET /drives/{admittedDriveId}?$select=id,driveType,owner, exact GET /drives/{sameDriveId}/items/{admittedItemId} with fixed select fields, exact drive owner recheck, identity recheck. Five calls for personal and seven work/school. Folder page: same initial proof, one GET /drives/{sameDriveId}/items/{sameFolderId}/children with fixed $select and reviewed $top, exact folder metadata recheck, exact drive owner recheck, identity recheck; seven personal and nine work/school. The personalized tenant literal is an attestation from future trusted verified acquisition, not invented from a response. Work/school organization and user rechecked around all reads. Owner facet is required and must contain the exact active Graph principal user ID, not group/application/device; documentLibrary rejected.

Item fields selected are id,name,size,lastModifiedDateTime,parentReference,folder,file,remoteItem,package,deleted,root. parentReference must explicitly match exact existing drive and item parent; child rows must have the exact requested folder ID as immediate parent. Optional nested path, parent name, SharePoint IDs and owner display name are verified bounded transient metadata and never projected. File/folder facets establish exact kind; file facet may carry provider-content hashes/MIME, validated transiently and never projected/requested as independent content. RemoteItem/package/deleted/root facets must be null or absent; if an entry is remote, malformed, outside the selected drive/folder or returned with unrequested fields (including secret access URLs), reject the entire operation. No content/download, thumbnails, sharing links, permissions, arbitrary SDK requests or follow-ups. Folder before/after full bounded title, parent ID, kind, size, count and modification timestamp must match, including clipped title tail. This is restrictive but does not establish an atomic provider snapshot.

All requests fixed https://graph.microsoft.com/v1.0, no redirects, cookies/proxy, retry, arbitrary path/parameters, content or write. Authorization, exact same grant, scope/expiry, independent revision/admission and deadline rechecked before/after requests and per bounded response chunk. Duplicate-free JSON, reject errors, closed response/nested shape, max 256 KiB and 45s total. Evidence captures response SHA-256 and retrieval timestamp for every call, optional sanitized Graph request-id UUID only; no raw body or headers. When rate limited or access changed, report failure/uncertainty, not a guessed result.

Structured Activity item metadata only: exact item ID/drive ID, kind, bounded literal name (up to 4096 validated characters, 512-character preview), provider size bytes as exact canonical decimal string (validated original nonnegative signed-64-bit integer; preserve values above JavaScript safe integer), modification timestamp, file child_count=null or provider folder childCount observed. For immediate child rows, parent_item_id is exact already reviewed folder ID; selected item's other parent ID not persisted. No owner display name, hierarchy path, content hash, MIME, raw provider links, recipient authority, personal memory or model context. The bounded page preserves provider returned order and enforces unique IDs; any nextLink indicates partial coverage and is discarded without parsing into, following, requesting or storing a continuation. It remains incomplete even for empty/no nextLink; folder childCount is a provider observation, not proof of full inventory. No recursive inventory or auto-import. Routine receipt reports bounded count and continuation/no-additional-page without titles/IDs.

## Integration hooks and fixture results

OneDriveConnector(account_id, subject, tenant_id, drive_id, revision, account_epoch, load_grant, *, session=None, clock, monotonic); OneDriveConnectionStore(directory,key,current_epoch,on_change,clock); OneDriveGrant.items are ItemBinding(item_id,kind); admitted_items returns exact map. Protected fields subject, tenant_id, drive_id, scopes, items:[{item_id,kind}], access_token, expires_at. Registry identity (subject,tenant_id,drive_id); CAPABILITIES, canonical_arguments, onedrive_plan.exact_arguments, mask_literals, matches_admitted, receipt_matches, details_reply, CLARIFY, NOT_ADMITTED; render_onedrive_receipt validates Evidence/serialized equivalent with optional host nonnegative task_epoch.

Evidence external_id=item_id; data.drive_id, item_id, microsoft_subject, microsoft_tenant_id, tenant_verification, account_id, grant_namespace, connection_revision, admission_epoch/account_epoch, source, untrusted_content, identity_before/after and drive_before/after_response, drive:{drive_id,drive_type,owner_subject}, item_before_response, item:{item_id,drive_id,kind,name:{text,characters,truncated},size_bytes,modified_at,child_count}, children_retrieved, contents_retrieved=false, remote_items_retrieved=false, download_links_retrieved=false, recipient_authorized=false, auto_import=false. List adds items same projection + parent_item_id, item_count, max_results, item_after and proof, page_response, coverage, complete=false, partial_reason. Provider IDs and provider texts remain literal Activity data only.

Initial 13/13 provider/grant tests passed in 2.042s; the subsequent exact large-integer size fixture also passed (11 provider tests, 2.320s), making 14 provider/grant tests total. Exact encoded GET routes/parameters verified, no provisioning, write or content request; work and synthetic personal identity, exact drive ownership and tenant, wrong consumer shape, library/remote/deleted/root/package/download URL refusal, explicit direct child membership and strict kind, one partial/empty page, no continuation or auto-admission, private nested path/owner/hash drop, full parent metadata drift, duplicate/count/response bounds, redirect/429/no retry, late revoke/grant change, exact literal proof, serialized receipt and independent grant encryption/CAS. Ruff and three-module mypy passed. No real provider consent, credentials, user data, app registration, public ingress or spending in the isolated tests.

    $env:PYTHONPATH='prototype;prototype/tests'
    .\.venv\Scripts\python.exe -m unittest test_pilot_onedrive_provider test_pilot_onedrive_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/onedrive_provider.py prototype/imperium/pilot/onedrive_plan.py prototype/imperium/pilot/onedrive_connection.py prototype/tests/test_pilot_onedrive_provider.py prototype/tests/test_pilot_onedrive_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/onedrive_provider.py prototype/imperium/pilot/onedrive_plan.py prototype/imperium/pilot/onedrive_connection.py

## Owner-local setup (fixture verified; actual owner identity and consent remain gated)

The [Microsoft desktop redirect documentation](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url) explicitly supports localhost HTTP with exact path and an ephemeral port ignored for registered matching. The [desktop registration guide](https://learn.microsoft.com/en-us/azure/active-directory/develop/scenario-desktop-app-registration), [Graph app registration](https://learn.microsoft.com/en-us/graph/auth-register-app-v2) and [authorization code PKCE](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow) support separately registered native public clients and targeted personal or work/school tenant selection. Use one independent actual OneDrive app, registered mobile/desktop public client with exact redirect http://localhost/vance-onedrive; no general web/spa redirect, no app secret or broad permissions. Actual registration/consent/tenant policy and personal owner-ID compatibility remain unverified. The separate app requests openid/profile for identity and only delegated User.Read + Files.Read for Graph, not offline_access, mutation, application role or alternate peer grant. Existing closed Microsoft setup uses one-use loopback state, PKCE S256, exact callback Host/path, signed Microsoft ID token from fixed trusted JWKS and audience/issuer/tenant/nonce/expiry checks. Access tokens remain opaque to the client; actual returned Graph scopes are checked rather than assuming successful GET means scope consent.

Local config example (placeholder app/drive IDs, do not commit the actual local profile):

    "onedrive": {
      "enabled": true,
      "client_id": "afafafaf-1234-9876-1234-abcdefabcdef",
      "expected_drive_id": "b!ExactExistingOwnedDrive",
      "operations": ["onedrive.item.get", "onedrive.folder.list"],
      "encryption_key_env": "VANCE_ONEDRIVE_OWNER_ENCRYPTION_KEY"
    }

Optional expected_subject is the exact canonical Microsoft Graph principal GUID if already known. expected_drive_id is REQUIRED and must be the provider's existing exact case-sensitive drive ID, not a URL, root, library path or alias. Caller must know the exact existing drive and 1–20 item IDs from that drive. No automatic drive discovery/provision, folder traversal or picker in this narrow setup. If unknown, do not guess or broaden scope; independently obtain the actual IDs through an authorized provider interface. No credentials, access token, refresh token or key values in local config.

Windows PowerShell 7.2+ private terminal command after actual independent app registration and existing owner configuration:

    .\ops\vance-onedrive-setup.ps1 -Account <existing-owner-id> -ClientId <registered-app-GUID> -TenantId <consumer-or-exact-tenant-GUID> -ExactItemIds

Use literal consumer only for a personal Microsoft account; otherwise exact actual work/school tenant GUID. Stop the owner runtime before setup (existing private owner worker lock). Use optional -InitializeEncryptionKey only for explicitly fresh independent key/state in protected default CurrentUser DPAPI directory; never rotate something already connected. Specify -ReplaceExisting explicitly for any prior grant revision; replacing a currently valid grant cannot silently rebind user, tenant or drive. Microsoft To Do, Outlook Mail, Outlook Calendar and OneDrive setup profiles reject peer client application or key reuse in both directions, including duplicated configured/process key/reference. Wrapper loads only the dedicated protected key into minimal child environment; no peer key/token or item IDs in command line. No new background runtime started.

Private terminal prints the preconfigured exact drive ID and asks for 1–20 exact unique item IDs before sign-in. Owner explicitly types READ ONLY to open the normal browser consent. Signed tenant/user/client are checked and Graph /me (plus organization for work/school) independently verified. The first digest review displays user, tenant, exact expected drive, ops, app and expiry; owner must type USE ACCOUNT ... before any drive/item metadata. Setup performs only exact preexisting /drives/{id} owner metadata and exact /items/{id} GETs, bracketed with current identity and drive owner/type proof. Returned metadata must establish exact drive membership and a nonroot local file or folder, never remote/shared library/package/deleted/resource link. It displays observed item kind and exact bounded literal metadata (size_bytes canonical decimal string, preserving integer precision) for the final ADMIT ... digest. On confirmation reread full bounded metadata, item membership, owner/user/tenant and exact prior revision/admission; only the confirmed exact kind+ID pins and protected finite access token are CAS-published. Any changed underlying name/metadata including clipped tails, changed owner/drive/tenant, invalid/expired review, scope drift or late revoke fails. No child page or file content is read during setup. Setup receipt explicitly distinguishes identity/drive/item metadata verified from child page not verified and file content not retrieved. No automatic refresh or reconnect; reauthorize explicitly after expiry. Local removal does not imply provider-side app revocation.

Owner-local fixture tests: **11/11 passed in 9.349s** actual disposable loopback callback + signed synthetic Microsoft issuer + exact Graph metadata HTTP, invalid state/Host/PKCE/scope/audience/nonce, exact account review before metadata, own drive and consumer mismatch refusal, exact item types/membership, raw content URL/remote/package refusal, large integer review exactness, stale/clipped metadata and late CAS revoke, explicit same-drive replacement, peer grant survival, terminal and worker lock, two exact review phrases. **7/7 copied Windows DPAPI launcher tests passed in 17.019s**, including independent config/key references, real disposable key protection, fresh-only initialization, malformed profile/drive rejection and all three reverse peer-wrapper collision gates. No actual Microsoft login, owner credentials, provider calls, public ingress, subscription or spending.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_onedrive_provider test_pilot_onedrive_connection test_pilot_onedrive_setup test_vance_onedrive_setup_launcher -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/onedrive_setup.py prototype/tests/test_pilot_onedrive_setup.py ops/test_vance_onedrive_setup_launcher.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/onedrive_setup.py

## Shared assistant integration and actual browser

The eighteenth implemented connector family uses the exact owner-literal
read path, separate review, durable executor and protected grant. The two
new exact operations bring the total to 21. No model or provider request is
made before approval. Known admitted files can read metadata but cannot be
listed as folders; child metadata never admits a new target. A compound or
unknown/aliased item cannot create work. The first source integration exposed
the folder-ID masking alias collision; the exact `children from` operation
alias was repaired without broadening the anchored argument parser. A
test-fixture method spelling was also corrected. Final four shared tests
passed including the three signed exact reads (file, folder and first page),
wrong type/child/limit, independent runtime and offline/revoke.

The exact integer file size is projected as a canonical bounded decimal
string, never a JavaScript Number; a fixture size `9007199254740993` is
preserved exactly in saved evidence and actual browser rendering. No number
rounding, provider owner names/paths, hashes, URLs or continuation token are
displayed in routine reply or model context. Seven independent V8 renderer
groups and eleven-family chooser with closed ID/kind and transport passed.

Actual authenticated Chromium `.vance/studio-onedrive-20261128/report.json`
passed seven stages: separate local setup guide and existing drive pin,
compound refusal, masked metadata-only file/folder chooser, Send→review
610.181 ms model0/GET0, nine fixed synthetic work-tenant Graph GETs only
after explicit review, partial counts-only receipt and literal inert Activity
with exact large byte count and UTC fraction, Company/offline isolation and
revoke preserving Asana. Strict browser closure 11→0. No actual Microsoft
account, personal drive compatibility, provider request, carrier, model,
microphone or spend. The independent setup suite also preserved all Microsoft
peer app/key gates (59 Python and 7 disposable DPAPI wrapper tests).

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_onedrive_workflow ops.test_read_provider_registry_contract ops.test_vance_owner_studio_provider_keys -q
.\.venv\Scripts\python.exe ops/test_voice_studio_onedrive.py --output .vance/studio-onedrive-20261128
```
