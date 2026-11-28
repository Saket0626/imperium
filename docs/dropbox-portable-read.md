# Dropbox portable metadata read adapter (integrated fixture evidence)

## Official provider and $0 feasibility

Current official docs checked 2026-11-28:

- [Dropbox Developer Support](https://www.dropbox.com/en_GB/developers/support) says developers are not charged for API app creation and users with free or paid accounts can use an app. The [developer guide](https://docs.dropboxapi.com/dropbox-api/docs/developer-resources/developer-guide) documents initial own-account development status, and a separate additional-user/production review path. This is documentation-level feasibility, not an actual account, plan or production approval.
- [Authorization](https://docs.dropboxapi.com/dropbox-api/docs/get-started/authorization) documents public desktop PKCE S256, an exact registered localhost redirect, explicit scopes and online (short-lived, no refresh) tokens. User-linked token exchange returns account_id, granted scope and finite expiry. Team-linked tokens instead return team_id and are not admitted.
- [Get Current Account](https://docs.dropboxapi.com/dropbox-api/api-reference/user-endpoints/users/get-current-account) requires account_info.read; [Get Metadata](https://docs.dropboxapi.com/dropbox-api/api-reference/user-endpoints/files/get-metadata) and [List Folder](https://docs.dropboxapi.com/dropbox-api/api-reference/user-endpoints/files/list-folder) require files.metadata.read. These are read-only RPC POSTs, not writes, under api.dropboxapi.com rather than the file-content host.
- [File Access](https://docs.dropboxapi.com/dropbox-api/docs/file-access) and [request formats](https://docs.dropboxapi.com/dropbox-api/docs/technical-reference/request-response-formats) accept file/folder IDs in the path argument. The adapter accepts only an exact case-sensitive opaque id:... literal, no path, namespace-relative selector, root empty path, link, or inferred item.
- [Team Files](https://developers.dropbox.com/en-us/dbx-team-files-guide) and [Path Root Header modes](https://docs.dropboxapi.com/dropbox-api/docs/technical-reference/path-root-header-modes) explain personal/team root and home namespaces. The root header validates the pinned current root and reports 422 when migration changes it. We refuse, never follow the supplied replacement namespace.
- [Error Handling](https://developers.dropbox.com/en-us/error-handling-guide) documents provider errors, request correlation IDs, and Retry-After. No automatic retries or account quota claims are made.

The intended independent app is a user-linked scoped **Full Dropbox** metadata-only app, because arbitrary existing user-selected Dropbox files are not confined to a dedicated App Folder. Request exactly account_info.read + files.metadata.read, with token_access_type=online and no prior-scope union, refresh token, content read/write, sharing, team, admin impersonation or app-only token. This is broader provider *metadata* reach than the local exact-item admission, not permission for broad runtime discovery. A successful runtime RPC cannot introspect the full OAuth scope set; the separate [owner-local online PKCE setup](dropbox-owner-setup.md) checks actual returned scopes, account/root and exact reviewed item identities before publication. That setup is fixture-verified, but no real app registration, owner credential/consent, provider request or spending occurred.

## Closed exact contract

Provider/namespace/app = dropbox / dropbox-read / dropbox. Separate protected grant and config (intended dropbox key, dedicated VANCE_DROPBOX_*ENCRYPTION_KEY, dropbox state path). Grant fields:

- subject: exact stable dbid:... account ID (never email/name).
- root: DropboxRootBinding(kind, root_namespace_id, home_namespace_id, team_id, team_member_id). User roots require root==home; team-space roots require distinct root/home and exact dbtid:... + dbmid:... pair. Team members can also have a user-kind root. Personal accounts require both team fields absent. The home_path of a team-space response is validated transiently; private user path/name and other account metadata discarded.
- scopes: exact account_info.read/files.metadata.read.
- items: 1..20 exact unique DropboxItemBinding(item_id, kind=file|folder). This is a stable item identity, not an admitted filename or path; its type must match current metadata. Current root-relative path must be provable; moves/renames of the exact admitted ID inside the pinned root are allowed on a new read, not ignored mid-listing.
- finite token/access expiry; token opaque printable and never logged, no refresh. Protected host publication and current independent owner epoch/revision; no manual token import, automatic child admission, automatic root migration or peer grant changes.

Operation `dropbox.metadata.get` takes `{item_id}`. Exact literal example: "Read Dropbox metadata for item ID id:...". A neutral item request does not falsely assert file versus folder type. Operation `dropbox.folder.list` takes `{folder_id, max_results=10}` with limit 1..20. Example: "List Dropbox folder ID id:... limit 10". No search, paths, URLs, multiple selectors, aliases, mixed mutations, print/download/share or implicit model-chosen IDs. IDs use a conservative bounded base64url-like subset (6..256 suffix characters); unusual unsupported IDs refuse rather than guess.

### Verified provider flow

- Metadata: exactly 3 RPC POSTs, users/get_current_account -> files/get_metadata -> users/get_current_account.
- Folder listing: exactly 5 RPC POSTs, account -> exact admitted folder metadata -> files/list_folder (once) -> same folder metadata -> account. Folder ID/type/name/root-relative path must remain consistent; initial and terminal account ID, enabled status, root/home namespaces and exact team/member IDs match the grant. No claimed atomic snapshot.

Account endpoint has no body/path-root header (as official sample). For file RPCs the only path selector is the exact admitted file/folder ID, and header Dropbox-API-Path-Root = {".tag":"root","root":"<pinned id>"}. No Select-User/Select-Admin, namespace-id mode or arbitrary root, URL/body from model. Responses with 422 or root/team drift fail closed, even if Dropbox returns the new namespace. Metadata request is path + include_media_info=false + include_deleted=false + include_has_explicit_shared_members=false. Folder listing additionally uses recursive=false, include_mounted_folders=false, include_non_downloadable_files=true, include_restorable_info=false, limit=reviewed integer; no shared_link, property-group selection or cursor/continue. Non-downloadable cloud documents may appear as metadata only. Direct child paths must be present and match the root-relative parent exactly with one additional component; no descendant recursion, duplicate item/path, deleted marker, mismatched kind or unknown identity. The adapter never turns any returned path or child ID into a new request.

The official list_folder limit is approximate: the provider may return slightly more rows than requested. Validate the *entire* bounded returned page (maximum 40 wire rows or fail closed), then project at most the exact reviewed limit. Never persist the omitted tail. Explicit coverage separates provider_returned, projected_entries, local_omitted and provider_has_more. One-page complete means only no further page reported and no local omission for the filtered **nonrecursive, mounted traversal disabled** view, not all Dropbox items or the entire mounted folder tree. partial_reason distinguishes provider continuation, local limit and both. No cursor retained, displayed, used or automatically continued, even if a page is empty but has_more=true.

Each request is bounded overall 45 seconds, 512 KiB JSON cap, strict duplicate-free JSON, no redirect/proxy/cookie/compression/retry. The local grant and current exact authorization are checked before and after every RPC and at result; revoked, expired or changed grant drops all provider data. 429 observes provider Retry-After in a shared process-local per-account gate; malformed/missing delay refuses subsequent calls in current process. No sleeping/retry, no durable rate-limit claim. Record per-call response SHA-256, retrieval timestamp and sanitized X-Dropbox-Request-Id if provided. No raw error/provider body in logs.

### Inert Activity result

Evidence item/entries carry only literal item ID, type, name, root-relative path_lower/path_display (display may be absent); file size, revision, exact UTC client/server-modified timestamps and reported downloadable flag or null. Reject unverified/malformed paths and content-bearing response fields. Dropbox JSON may include additional sharing/lockholders/custom properties/content hash/profile metadata; discard these entirely, no traversal, contact inference or import. Provider data remains authenticated local Activity only, escaped literal text. Routine deterministic reply reports exact read and projected counts, provider/local partial status; never raw file names, paths, IDs, cursor, identities, sharing details or contents. No model prompt/memory/index or permission inference. Independent disconnect/revoke must remove stored retrieved data and exclude private/offline sessions before live use.

## Integration and fixture evidence

Connector: DropboxReadConnector(account_id, subject, root, revision, account_epoch, load_grant, *, session=None, clock, monotonic, rate_gate). Grant fields as above; connector registry identity fields ("subject","root"). DropboxConnectionStore separate protected grant lifecycle. Plan: dropbox_plan.exact_arguments, canonical_arguments, mask_literals, matches_admitted, receipt_matches, details_reply / CLARIFY / NOT_ADMITTED. Receipt: render_dropbox_receipt supports actual Evidence and exact serialized Evidence (requires explicit verified field), strict projected shape + exact optional host task_epoch; current grant pin via plan. Shared registry/engine/UI intentionally not modified; no live capability advertisement or setup claim.

16 focused passing test methods (13 provider/plan, 3 protected lifecycle). Actual disposable HTTP maps only the three fixed RPC POST routes to loopback, verifies exact headers and bodies, personal and both team root modes, exact root migration/identity/revoke/race/expiry, metadata type/path and direct-child proof, approximate-limit over-return including omitted tail validation, continuation honesty, raw cursor/content/account/sharing exclusion, malformed/forged receipt, serialized host receipt, strict literal targeting, rate-limit/no retry/redirect and encrypted peer grant isolation. Final focused run 16/16 in 1.701 seconds, Ruff and three-module mypy pass. No live provider/account access or expenditure.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_dropbox_provider test_pilot_dropbox_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/dropbox_provider.py prototype/imperium/pilot/dropbox_connection.py prototype/imperium/pilot/dropbox_plan.py prototype/tests/test_pilot_dropbox_provider.py prototype/tests/test_pilot_dropbox_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/dropbox_provider.py prototype/imperium/pilot/dropbox_connection.py prototype/imperium/pilot/dropbox_plan.py

## Actual integrated Studio browser evidence (2026-11-28)

The first disposable Chromium run verified the setup guide with no provider
call, then timed out on an incorrect test substring for the unadmitted reply.
Original `.vance/studio-dropbox-browser-20261128` preserved; owned closure
42→0 with root exit0. Corrected fixture-only phrase, no runtime edits.
The fresh actual retry passed exact file/folder masked saved targets (file
metadata only, folder page available), copied the 10-item request into the
empty composer with no model/work/provider until explicit Send, edited limit
2, exact reviewed payload and approval, five fixed read-only synthetic RPC
POSTs. Provider returned 3, review limit projected 2, one omitted and another
provider page reported: both partial reasons visible. No cursor or nested
sharing/account/content data stored, no raw model/routine claim; literal
names/paths Activity-only, private/offline isolation and reviewed revoke
with fresh Discord peer preserved. Five screenshots and report
`.vance/studio-dropbox-browser-20261128-retry/report.json`, graceful strict
owned closure 20→0/root exit0. No live Dropbox account, consent or spending.