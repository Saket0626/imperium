# Microsoft OneNote: independent transient metadata read (fixtures only)

## Official access and policy

Reviewed 2026-11-28 against Microsoft's primary documentation:

- [OneNote overview](https://learn.microsoft.com/en-us/graph/api/resources/onenote-api-overview?view=graph-rest-1.0) and [permissions reference](https://learn.microsoft.com/en-us/graph/permissions-reference#notesread) document delegated access for personal and work/school accounts and read-only Notes.Read. Add User.Read for exact signed-in principal/organization checks, no application actor, Notes.Create, Notes.Read.All, Notes.ReadWrite or refresh.
- [Get notebook](https://learn.microsoft.com/en-us/graph/api/notebook-get?view=graph-rest-1.0) and [notebook resource](https://learn.microsoft.com/en-us/graph/api/resources/notebook?view=graph-rest-1.0) document exact notebook ID, userRole and isShared. Owner role and isShared=false are additional VANCE restrictions, not broader provider authorization. Notes.Create is a provider permission option for metadata but permits writes, so it is rejected.
- [OneNote structural GETs](https://learn.microsoft.com/en-us/graph/onenote-get-content) documents exact notebook, section and page metadata paths and bounded select/expand/top parameters. [Stable section resource](https://learn.microsoft.com/en-us/graph/api/resources/onenotesection?view=graph-rest-1.0) identifies parentNotebook relationship. The standalone section-get documentation redirects to beta; the structural GET guide describes exact section entity reads and v1.0 resource links it. This fixture uses only v1.0. Production endpoint/field behavior (including nested projections and role serialization) needs explicitly authorized live confirmation. No beta fallback.
- [Section page listing](https://learn.microsoft.com/en-us/graph/api/section-list-pages?view=graph-rest-1.0) supports Notes.Read, fixed section, parent projection and top up to 100. Cap at 25, always describe bounded first page, never infer total from absent continuation. Page body and preview are separate documented endpoints; never call them.
- [Graph standard/metered overview](https://learn.microsoft.com/en-us/graph/metered-api-overview) and [metered list](https://learn.microsoft.com/en-us/graph/metered-api-list): standard API access within defined usage thresholds is included in an existing user license; OneNote was not listed as metered. No account/license, app registration, consent, entitlement or service provisioning verified. No upgrades or billing.
- [Microsoft APIs Terms of Use](https://learn.microsoft.com/en-us/legal/microsoft-apis/terms-of-use) §5 requires necessary processing consent, keeping local stored data current and implementing corrections/restrictions/deletion, retention/deletion, privacy statement and revocation access. [Graph best practices](https://learn.microsoft.com/en-us/graph/best-practices-concept#storing-data-locally) recommends real-time retrieval and caching only where necessary for a covered use case. This slice elects **transient-only** metadata (including hashes/counts and fetched IDs), stricter than restricting caches. A future actual setup needs verified privacy/retention/disposal and applicable organization consent policy; not claimed complete.

## Exact contract

Namespace microsoft-onenote-read, provider microsoft-onenote, suggested app ID onenote, independently protected grant/key/client. Grant fields: subject GUID, tenant_id GUID (personal tenant attested by independently verified setup, not inferred from /me; organization ID bracket for work/school), exact scopes ["Notes.Read","User.Read"], notebooks list of 1–20 owner-selected opaque IDs, sections list of 0–20 exact pairs {notebook_id,section_id} where notebook admitted and section unique, finite access_token/expires_at. No content, label, page IDs, inventory, refresh or auto-import in durable grant.

- onenote.notebook.get: {"notebook_id":literal}
- onenote.section.get: {"notebook_id":literal,"section_id":literal}
- onenote.pages.list: {"notebook_id":literal,"section_id":literal,"max_results":1..25} (default 10, canonical args fill default)
- Exact phrase examples: "Read OneNote notebook metadata for notebook ID ..."; "Read OneNote section metadata for notebook ID ... section ID ..."; "Read OneNote pages from notebook ID ... section ID ... limit 5". Optional Microsoft/my prefixes. Entire confirmed literal required; no model guessed ID, URL or arbitrary filter; no automatic selection by provider/model content.

Provider: OneNoteConnector(account_id, subject, tenant_id, revision, account_epoch, load_grant, *, transient_output=True, session=None, clock, monotonic). Fails closed at construction by default before grant/network. Fixed GET /v1.0/me?$select=id; /organization?$select=id only for attested work/school context with exact organization match; /me/onenote/notebooks/{notebook ID} fields id,displayName,isShared,userRole,lastModifiedDateTime; exact section metadata with parentNotebook(select=id); one exact section /pages bounded top/select/expand both parentNotebook and parentSection IDs. Pages must match both parent pins; duplicate/wrong/extra fields fail, including body/preview/resources/web links. Metadata and identity bracketed pre/post (4 personal notebook GETs, 8 organizational section GETs, 9 organizational page GETs). Full unprojected metadata compared to detect changed clipped-name tail. No credentials in URL, redirects, continuation follow, retry, arbitrary paths, other users, groups, sites, shared notebook, inventory traversal or automatic provisioning. Bounds 256 KiB per response, 45s operation, permission/grant checks through streamed chunks.

Receipt exposes bounded literal page title previews (512 characters from at most 4096 validated characters) and exact modification timestamps only in detached transient display, plus notebook and section name previews and ownership checks. Empty titles supported. No external IDs, token, raw context/hash, continuation or principal in display. Coverage non-atomic bounded first page and no total verification; complete=false whether continuation reported or absent. Counts and metadata are not routine/durable replies; render_onenote_receipt is transient only. durable_audit_receipt exact provider,operation,verified,retrieved_at,provider_metadata_persisted:false; never serializes source content/counts/IDs. receipt_matches verifies exact protected current principal/tenant/revision/admission and all closed evidence fields.

The host registers OneNote as `transient-only` using the same closed delivery,
disposal and generic-audit boundary as Classroom; no durable provider result,
carrier reply, model or playback. Separate owner-local delegated OAuth
registration and exact notebook/section metadata-only review/recheck (no page
reads during setup) is implemented at the fixture boundary below, not a live
entry. Real Microsoft organization policy, retention/consent, exact role and
nested projection behavior, access availability and live owner experience are
unverified. No real provider use, credential access or spending.

## Verified fixture evidence

13/13 focused tests passed (1.899s): 10 actual disposable loopback Graph read/plan/transient receipt tests, 3 protected independent grant/CAS tests. Exact destination/GET/query/auth, personal/work identity pre/post, owner/unshared notebook and exact section/page parent checks; no unadmitted/default host/invalid args; no HTML/preview/content links or nested extra fields; partial/empty no complete claim, duplicate/count bounds, changed clipped-name tail, revoked/stale-scope, rate limit/redirect without retry; strict serialized evidence and host task_epoch; display excludes IDs/hash; audit excludes content/counts, independent protected key/peer revoke, expiry/epoch cannot revive.

    $env:PYTHONPATH='prototype;prototype/tests'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_microsoft_onenote_provider test_pilot_microsoft_onenote_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/microsoft_onenote_provider.py prototype/imperium/pilot/microsoft_onenote_connection.py prototype/imperium/pilot/microsoft_onenote_plan.py prototype/tests/test_pilot_microsoft_onenote_provider.py prototype/tests/test_pilot_microsoft_onenote_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/microsoft_onenote_provider.py prototype/imperium/pilot/microsoft_onenote_connection.py prototype/imperium/pilot/microsoft_onenote_plan.py

## Independent desktop admission fixture

The new OneNoteSetup class uses existing signed Microsoft Desktop OIDC, PKCE, exact delegated scope and finite callback primitives. The shared Microsoft setup profile table now contains the exact closed OneNote profile and existing Microsoft setup launchers check its peer app/key independence. Fixtures use that real closed profile against only simulated endpoints. No real Microsoft app, consent or credential. The module and PowerShell entry both fail before loading config, keys or browser; do not advertise either as runnable live setup.

Exact closed profile: onenote -> (microsoft-onenote, microsoft_onenote, /vance-microsoft-onenote, ["Notes.Read","User.Read"]). Microsoft public desktop redirect registration http://localhost/vance-microsoft-onenote with ephemeral bound IPv4 loopback and exact registered Host/path/state/nonce, code verifier, issuer/audience, OIDC signed identity. Existing [Microsoft redirect restrictions](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url) and [authorization-code flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow) apply; actual app registration and tenant consent remain explicit gates. No offline_access, manual token paste or refresh.

Future host config exact microsoft_onenote profile: enabled=true, metadata_retention="transient-only", unique public client_id GUID, independently attested tenant_id GUID, intended expected_subject GUID (no guessed account), nonempty unique operations subset, dedicated VANCE_MICROSOFT_ONENOTE_*ENCRYPTION_KEY. State protected separately under microsoft-onenote/microsoft-onenote-read.sqlite3. Peer client IDs and key refs/known process key collisions rejected in both directions by the closed profile and Windows peer launcher checks. No existing peer key/client file read. Normal owner-local runtime accepts only its independent existing protected key; actual key creation and live consent are not enabled.

Trusted host must provide exact transient_host_ready and policy_ready checks returning True throughout, including during OAuth and each HTTP chunk; never a user-supplied unchecked boolean. OneNoteSetup claims existing owner worker lock and pins enabled/provisioned non-local owner route, namespace admission, protected revision and exact mirror. Three one-use reviews:

1. Owner-selected notebook and section literals, intended subject/tenant/client, scopes, operations and explicit replacement revision before consent. Disclose that Notes.Read permits page body access even though this implementation will never request page bodies.
2. Exact verified signed-in subject and tenant, /me and /organization where applicable, confirmed before any metadata read.
3. Exact unshared owner notebook and exact section parent membership metadata, full read and post-read identity bracket, transient bounded title previews. Compare full raw metadata again after final review within original deadline; no page list, content, previews, inventory, other user's notebooks or To Do discovery accepted. Host cannot change selected IDs after initial review.

Publish only selected owner-entered IDs, exact subject/tenant/scopes and protected finite access token/expiry by revision+admission CAS. Return only host booleans and counts of *owner-selected* admissions, never provider result counts or titles/IDs/inventory. Closed review state and credential are cleared; fixture terminal never stores provider metadata, hashes or raw OAuth responses. No rebind if existing live identity differs, no replay after cancel, expiry, owner change, policy loss or worker fence.

Final closed-profile focused source run: 23/23 (5.288s), 13 provider/grant and 10 actual local signed OIDC/PKCE review tests (including exact 900-character paired ID boundary). Full Microsoft peer regression: 79/79 (78.412s), covering existing To Do/Mail/Calendar/OneDrive and new OneNote Python setup plus actual copied Windows launcher suites. The two runs have 10 overlapping tests; 92 distinct tests passed. The OneNote Windows tests verify the hard gate and reverse peer independence for all four existing wrappers (missing/duplicate app, alias and shared process keys rejected, distinct keys admitted). Tests cover three explicit reviews and exact callback/path/scope, invalid state/Host/duplicate and valid callback, signed intended subject/tenant (personal and work), denied broad scope/wrong audience/refresh token, no network before invalid initial/host/policy, no To Do or page reads, shared/reader/owner/parent mismatch, clipped-title change, worker lock, expiry, revoked policy/owner epoch, explicit replacement/unchanged prior and stale digest, bidirectional separate app/key profile collisions, no provider metadata stored, worker closed. Ruff and mypy for source modules and the shared Microsoft profile passed.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_microsoft_onenote_setup test_pilot_microsoft_onenote_provider test_pilot_microsoft_onenote_connection test_vance_microsoft_onenote_setup_launcher -q

## Integrated host and browser verification

The normal Studio exact local review accepts only an owner-entered admitted
notebook or exact notebook/section pair. Both IDs are individually capped at
512 characters, 900 combined, to fit the review envelope; setup and plan reject
larger pairs. The separate masked chooser supports up to twenty notebook and
twenty section targets, prepares an editable exact literal, never sends it.
Three new integrated source cases passed (5.875s), actual synthetic checked
Graph HTTP after approval, one-use generic audit and transient panel, no SMS
task or model, no HTTP after scope loss, peer retained after revoke, and exact
configuration/pair-envelope checks.

Actual authenticated Chromium completed six stages on the first run: exact
pair chooser/no automatic dispatch; one-use bounded page layout with literal
inert provider title and generic Activity/status; exact section metadata then
private entry, clearing and explicit End; fresh normal rejoin/notebook review;
active grant revoke, rejoin with no old literal and unrelated Tasks grant
untouched; clean closure. 23 fixed synthetic Graph GETs after explicit review,
0 model calls or spend, no returned literal in SQL, desktop and 390px mobile
layout visually inspected, no overflow, strict owned Chrome job 11→0.
`.vance/onenote-transient-browser-20261128/report.json`. Independent production
JS gates include exact provider projection, bounded pair, inert literal rendering,
no replay/clipboard and regression of Classroom's own closed renderer.

Exact next gate: verify actual independent app/tenant/subject, consent and
retention policy, protected key and exact v1.0 endpoint role/projection before
live use. The shared closed profile and transient host do not enable the
hard-disabled OneNote setup entry. No actual provider request, purchase,
billing, new app or protected owner credential in this slice.
