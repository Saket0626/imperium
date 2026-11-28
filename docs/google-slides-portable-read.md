# Google Slides independent exact metadata and page text read

## Integrated owner workflow and Studio evidence

The fourteenth implemented connection family (thirteenth independent read
family) is now present in the same Studio catalog, executor, exact review,
Activity, local removal, capability-truth and receipt guard. Signed owner
SMS and authenticated local text/voice can prepare the two explicit exact
requests with no model call or reservation; permission, current grant and
dispatch revalidation remain unchanged. The read result cannot confer any
new target admission or action authority.

The setup guide, masked presentation ID and exact numbered saved-page choice
are transitory local controls. Metadata-only bindings offer no page choice.
Each page selector validates its exact parent and unique page ID; it merely
copies editable text, never sends, queries, authorizes work or creates a task.

67 combined integrated source tests passed in 49.743s, including read adapter,
grant, signed SMS exact metadata/page workflows, owner local scope, no early
provider access, no model usage, private/offline isolation, independent config/
DPAPI launch, registry/chooser and existing exact planner. The setup suite below
separately passed 61 tests (overlapping provider/grant tests; not additive).
Nine production V8 suites passed, including Slides literal text/metadata,
UTF-16/identity/coverage guards and seven-family chooser/controller fences.

Actual Chromium attempts were retained in distinct output directories:

- `.vance/studio-google-slides-20261128`: incorrect fixture-only guide selector,
  strict graceful 42→0.
- `.vance/studio-google-slides-20261128-retry`: actual chooser exposed missing
  Slides namespace in the browser transport allowlist; fixed at source,
  strict graceful 40→0.
- `.vance/studio-google-slides-20261128-integrated`: exact review and provider
  read succeeded; an overly broad fixture scanned collapsed structured
  receipt DOM and incorrectly demanded raw text be absent from the entire
  authenticated body. Corrected to assert routine receipt/chat counts-only,
  collapsed inert structured evidence, and full removal in private/offline/
  revoked contexts. Strict graceful 20→0.
- `.vance/studio-google-slides-20261128-final`: all seven stages passed. Masked
  admitted presentation/selected page, unadmitted pair refusal, explicit Send
  to exact unapproved review in **510.171 ms** (one sample), no model calls or
  GET before approval. Five synthetic GETs confirmed exact read, partial direct
  text and legitimate viewer revision absence. The literal fixture text/title
  were not in the conversational reply or model history; inert structured
  review/Activity only. Company/offline/revoke with Dropbox preserved, five
  screenshots; strict graceful 20→0, root exit 0. No real provider, carrier,
  audio or spending.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest test_pilot_google_slides_workflow test_pilot_google_slides_provider test_pilot_google_slides_connection test_pilot_capability_truth test_pilot_connection_directory test_pilot_integration_catalog test_pilot_studio_read_targets test_pilot_exact_owner_reads test_vance_owner_studio_provider_keys
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_google_slides.py --output .vance/studio-google-slides-20261128-final
```

## Official API and $0 scope

Current official Google documentation checked 2026-11-28:

- [Slides usage limits and pricing](https://developers.google.com/workspace/slides/api/limits): standard Slides REST API use is available without additional charges, under per-minute quotas. This connector uses REST, not Slides MCP scaled-tier features or paid quota increases. Actual project/API/account entitlement is not verified.
- [presentations.get](https://developers.google.com/workspace/slides/api/reference/rest/v1/presentations/get) and [presentations.pages.get](https://developers.google.com/workspace/slides/api/reference/rest/v1/presentations.pages/get) document exact GET endpoints and the presentations.readonly scope, and a comments-omitted read mode. We do not request Drive, write, export, thumbnail or comment scopes.
- [Field masks](https://developers.google.com/workspace/slides/api/guides/field-masks) and [basic reading](https://developers.google.com/workspace/slides/api/samples/reading) document requested partial fields and ordered slide ID retrieval; page element field masks preserve rows without the requested shape data. No unmasked presentation or page request.
- [Presentation resource](https://developers.google.com/workspace/slides/api/reference/rest/v1/presentations) and [Page resource](https://developers.google.com/workspace/slides/api/reference/rest/v1/presentations.pages) describe slides, page/element IDs, page types, omitted default isSkipped=false and revisionId. A revision is opaque, may change for internal reasons, and is only returned when the user has edit access; absence for a viewer is legitimate. No revision equality or atomic snapshot claim if not supplied.
- [Text resource](https://developers.google.com/workspace/slides/api/reference/rest/v1/presentations.pages/text), [text structure](https://developers.google.com/workspace/slides/api/concepts/text), and [range/index documentation](https://developers.google.com/workspace/slides/api/reference/rest/v1/presentations/request) describe direct literal TextRuns, structural paragraph-marker ranges, AutoText dynamic content and Unicode code-unit/surrogate-pair offsets. This adapter verifies literal run offsets and does not reconstruct dynamic, structural, inherited or visually ordered text.

Use a separate finite host-attested grant containing exactly `openid`, `https://www.googleapis.com/auth/userinfo.email` and `https://www.googleapis.com/auth/presentations.readonly`. Identity is proven via fixed userinfo GET before and after the content operation, exact subject and email_verified=true, never an email address as authority. User profile fields stay out of receipts. Runtime success cannot introspect the full token scope set; a separate host OAuth acquisition verifies the actual returned scope and identity before protected publication. No live new client/API enablement, Google consent, token or actual presentation access occurred. Separate key `VANCE_GOOGLE_SLIDES_*ENCRYPTION_KEY`, config `google_slides`, provider state `google-slides`; no reuse of existing Gmail/Calendar/Workspace/Sheets/Tasks grants or developer credentials.

## Owner-local setup (fixture verified; no live consent yet)

Use Google's official [installed application OAuth flow](https://developers.google.com/identity/protocols/oauth2/native-app), with an explicitly separate Desktop OAuth client in a project where Slides API is enabled. Save the client JSON privately outside the checkout; use a distinct local absolute client file and Google client ID, not a copy of another Google profile's credentials. VANCE's config and wrappers reject the same client file path in either direction with Sheets/Contacts/Tasks (path distinctness by itself cannot prove distinct cloud client IDs). The Google Slides profile is a closed fourth profile of existing desktop PKCE; callback path `/slides/oauth/callback`, unique state and verifier, restricted exact redirect/host, online access only. No arbitrary scopes or endpoint/redirect overrides, no refresh token or automatic reconnect. A finite access token is accepted only on exact returned scope equality. Scope may allow reads of other Google Slides documents at provider level; the local admission confines runtime to an exact presentation and separately selected pages. API metadata only proves readable access under verified subject, not editorial role or ownership. No inference of owner/editor role from identity or revision.

Stop the owner Studio/worker first. Configure `google_slides` with separate `enabled`, operations exactly `slides.presentation.get` and/or `slides.page.read`, absolute `client_secrets_file` outside checkout and `encryption_key_env` matching `VANCE_GOOGLE_SLIDES_*ENCRYPTION_KEY`. Existing owner store/authenticated route must be eligible. In a private owner-local PowerShell 7 terminal, use one of:

    .\ops\vance-google-slides-setup.ps1 -Account <owner-id> -ExpectedEmail <intended-google-email> -PresentationId <literal-presentation-id> -MetadataOnly
    .\ops\vance-google-slides-setup.ps1 -Account <owner-id> -ExpectedEmail <intended-google-email> -PresentationId <literal-presentation-id> -PageId <literal-slide-id>,<second-id>
    .\ops\vance-google-slides-setup.ps1 -Account <owner-id> -ExpectedEmail <intended-google-email> -PresentationId <literal-presentation-id> -PickPages

The first mode needs the metadata operation; the other two need page read configured. `-PageId` supports 1–20 unique literal slide IDs; the explicit picker only works for one exact already-entered presentation. **No deck list/search**: Google Slides has no list presentations endpoint and no Drive scope is requested. Paste only literal IDs into the command, never token, password or OAuth code. If setting up the first protected key in empty state, use explicit `-InitializeEncryptionKey`; this refuses when key/state already exists. The wrapper uses current-user DPAPI through the shared secret reader, passes only its key to a clean child environment, and never prints a secret. Existing grants require explicit `-ReplaceExisting` (whole prior Slides local allowlist replaced by this setup's one deck), never implicit merging. The owner should choose whether to continue using the API and be aware that local removal and provider-side Google authorization are separate.

Initial private review states exact deck, page mode, scopes and offered read operations; only `READ ONLY` opens consent. The picker verifies intended email/subject before the independent `PAGE READ ONLY` review and makes one exact bounded presentation metadata GET bracketed by identity checks; it shows at most the first 50 slide IDs with ordinals and skip state, title preview, actual count and clear omission. Select exact numbered rows (maximum 20); empty/invalid selection cancels, no fallback/discovery/body requests. Exact mode may select a valid ID outside the 50-row preview, still requiring actual membership in the fully validated bounded metadata list. Metadata-only is separately explicit and admits no page body. Pre-final identity and complete bounded metadata are reread, title/membership/skip states/revision if supplied must remain stable; after final `CONNECT`, exact identity and metadata are reverified under original review deadline. Picker candidate changes, subject drift, expired consent, stale owner/admission/revision, active worker or peer mismatch fail closed. A protected CAS publishes only exact IDs, subject, finite token and scopes; transient title/selection review is not stored in journal, memory or model. Final result only reports counts and metadata verification, never claims a body/page or handset read. Exact mode uses six GETs; picker uses ten (all GETs exact userinfo or fixed metadata of the chosen deck). No `pages.get`, raw slide content, automatic page admission, remote write or import during setup.

## Closed operations and exact admission

- Provider `google-slides`, namespace `google-slides-read`, app ID `slides`.
- `slides.presentation.get`: `{presentation_id}`. Example: **Read Google Slides metadata for presentation ID DeckFixture_A123**. Reads title, opaque revision if supplied, reported total slide count and at most 50 ordered slide IDs (with actual report/default skip state). Never reads slide body text.
- `slides.page.read`: `{presentation_id,page_id}`. Example: **Read Google Slides text from presentation ID DeckFixture_A123 page ID page:Fixture_55**. Requires that exact separately admitted presentation/page pair and current actual membership in that presentation's `slides` array. No page number, guessed page, alternate presentation, URL, attachment, whole deck, arbitrary route or mixed mutation. A page ID from the metadata listing does not grant body-read permission or automatic admission.
- Grant `GoogleSlidesGrant` holds exact Google subject, finite access token expiry, exact scopes and 1..20 `SlidesPresentationBinding(presentation_id, page_ids)`; metadata-only presentation may have empty page_ids. At most 20 explicitly admitted pages per deck and 100 total; exact object IDs are deck-local. IDs use bounded safe opaque characters; presentation IDs 1..256 alphanumeric/underscore/hyphen, page IDs begin alphanumeric/underscore with 5..128 alphanumeric/underscore/hyphen/colon. Unsupported IDs refuse rather than interpreting URL/path. No refresh, token import, automatic page discovery or permission inference.

### Verified GET sequence

Metadata operation: 3 GETs, exact `USERINFO_URL` -> `slides.googleapis.com/v1/presentations/{presentationId}` -> same userinfo. Page read: 5 GETs, userinfo -> exact parent metadata -> exact `/presentations/{presentationId}/pages/{pageObjectId}` -> same parent metadata -> userinfo. The page ID must be in both complete bounded observed slide lists; parent title, raw ordered membership/skip states and optional revision must agree. Exact page response object ID, explicit pageType if returned, skip state and revision must match. If pageType omitted, proof is actual `slides` membership under exact parent (not inferred from ID syntax). Master/layout/notes page response or nonmember page refuses. If revision supplied on all three reads, identical revision is the observed consistency check; a changed/missing-on-one response fails closed. If all omitted, no revision consistency or content-snapshot claim. Presentation metadata always reflects only that read, not a historical version assertion.

Every exact read has fixed `commentsViewMode=COMMENTS_VIEW_MODE_OMITTED` and field mask:

    presentationId,title,revisionId,slides(objectId,slideProperties.isSkipped)
    objectId,pageType,revisionId,slideProperties.isSkipped,pageElements(objectId,shape.text.textElements(startIndex,endIndex,textRun.content))

No notesPage, notes/master/layout fields, comment or anchor, thumbnail, image URL/data, styles/link metadata, table/group/WordArt/embedded chart/video fields, inherited text or any export/download. A literal URL in the text is just text, never loaded or made into an action. Strict masked-response validation rejects unexpected fields (including nested forbidden data); there is no fallback to an unmasked request. Actual returned page-identity and page-element IDs share a namespace; reject duplicate IDs or collisions with parent slide IDs. All calls have 45s overall deadline, 512KiB per response, strict duplicate-free JSON, no redirects, compression, proxy, cookies, retries or provider writes. A 429 aborts without automatic retry; actual provider quota and backoff are not bypassed. Current local grant, exact admission pair, subject, epoch, revision, expiry and permission rechecked before/after each call and before release. Late revoke/changed binding/result mismatch drops the entire response. Save per-response source SHA-256 and retrieval time, not raw response.

### Bounded projection and truthful coverage

The presentation endpoint has no page-ID pagination or count limit. Bound wire response and validate all returned slide IDs (maximum 1,000; beyond cap fail rather than silent truncation). The metadata Activity projects at most the first 50 IDs in actual presentation order, with total/omitted counts and a title preview (512 of at most 4,096 characters). Metadata complete refers only to those requested fields with no local omission, never complete deck contents. A page read may verify its exact admitted membership outside the 50-ID metadata preview using the full bounded transient list; only the selected membership (ordinal, skip state, total count and full-list fingerprint), title preview and target page are saved, not other page IDs.

The page mask returns top-level element IDs and direct shape TextRun content/indices only. An element without the masked content counts as nonprojected; we do not identify its hidden type. Non-run text descriptors (e.g. paragraph marker or masked dynamic text) may have overlapping ranges; they are counted and omitted, never treated as literal text. Actual literal runs must have well-formed nonoverlapping source offsets within each shape. Zero start offset may be absent; preserves exact UTF-16 code-unit length, including surrogate pairs. Preserve per-shape source offsets and top-level provider element order, not visual reading order. Do not concatenate across unknown gaps, expand bullets or dynamic slide numbers, translate, infer hidden text, or reconstruct inherited layout/master content.

Validate at most 512 wire page elements, 4,096 descriptors, 8,192 characters per raw literal run and 128,000 raw literal characters total; beyond limits fail closed. Project at most 100 literal runs, each 1,000 characters, with total 12,000-character preview. Validate the entire bounded wire page even when later runs will be omitted; no malformed omitted-tail success. Evidence includes shape ID, provider element ordinal, exact start/end offsets, bounded literal text, original character count/truncation on projected rows and exact returned/projected/omitted run and character counts. No unprojected text saved. Page `complete=false` always: direct top-level shape text only, not full slide text or deck. Explicitly distinguish preview-limit omission from intentionally excluded unsupported structural/visual/nested content. Revision not supplied is reported, not invented.

### Inert local presentation

Titles, IDs, revision IDs and text are **untrusted literal authenticated Activity only**. Never model instructions/memory, training, external links, rendered HTML, auto actions or permission. Routine deterministic receipts report slide counts/ordinal, projected run/omission status and revision availability, never raw title, body, object IDs or scope data. No notes/comments/etc. fetch and no inferred completion from partial provider data. Independent revocation must retire provider copies and exclude offline/private contexts before any live use.

## Integration and fixture evidence

`GoogleSlidesConnector(account_id, subject, revision, account_epoch, load_grant, *, session=None, clock, monotonic)`, `GoogleSlidesConnectionStore`, `GoogleSlidesGrant.presentations` tuple, `CAPABILITIES`, `canonical_arguments`. Registry connector identity fields `(subject,)`. `google_slides_plan.exact_arguments`, `mask_literals`, `matches_admitted`, `receipt_matches`, `details_reply`, `CLARIFY`, `NOT_ADMITTED`; `render_slides_receipt` validates exact Evidence object or exact serialized dict (explicit verified required), strict projection including optional host-added nonnegative integer `task_epoch`. Metadata external_id is presentation ID; page external_id is selected page ID with exact parent and membership evidence. Host-only `setup_owner_slides(...)`, `google_slides_setup.main`, `ops/vance-google-slides-setup.ps1`, closed desktop `profile="slides"`. Shared registry/engine/UI integration is coordinated separately. Actual separate live consent/setup remains unverified.

17 focused test methods passed (14 provider/plan, 3 protected lifecycle), final run 1.847 seconds. Actual disposable HTTP maps only fixed userinfo and exact Slides GETs to loopback, verifies field masks and path encoding; presentation omission/empty, viewer revision absent and supplied revision agreement, exact page membership beyond preview and skipped state, multi-script/emoji UTF-16 and structural omission, no notes/style/link/image/group/table/AutoText payload, duplicate and malformed IDs/offsets, hard wire and local preview caps, invalid omitted tail, identity/revision/membership drift and late revoke, no redirects/retry, serialized/forged receipt, exact pair plan, encryption and independent peer revoke. Ruff and three-module mypy passed. No live account access, extra consent, provider requests, spending, or actual presentation data.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_google_slides_provider test_pilot_google_slides_connection -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/google_slides_provider.py prototype/imperium/pilot/google_slides_connection.py prototype/imperium/pilot/google_slides_plan.py prototype/tests/test_pilot_google_slides_provider.py prototype/tests/test_pilot_google_slides_connection.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/google_slides_provider.py prototype/imperium/pilot/google_slides_plan.py prototype/imperium/pilot/google_slides_connection.py

Owner-local setup adds 11 test methods plus 7 copied Windows wrapper/DPAPI tests. Actual disposable localhost OAuth callback and token exchange prove closed Slides-only scopes, S256 and one-use state/code; reject all three peer profile callbacks/exchanges, broad/missing scopes, refresh tokens and retry. Actual metadata HTTP and SQLite prove exact mode and metadata-only replacement, first-50 picker with explicit selection, stable title/membership/revision, prior principal pin, no page GET, no network before review/after cancellation, worker lock, scope/expiry/deadline/admission races, encrypted exact authorization and untouched Tasks peer. Copied Windows wrappers use temporary synthetic DPAPI files and child-only synthetic environment (no real credentials); cover all modes and reverse client-path collisions. CLI fixture explicitly checks profile selection and all existing peer paths in both directions before consent. The corrected combined setup/provider/connection/three existing Google setup regression + Slides wrapper command passed **61/61 tests in 23.667s**. Ruff and mypy for the two new/changed setup modules passed. One earlier combined command contained a nonexistent separate OAuth test module; actual desktop OAuth tests reside in the setup suites, and the corrected invocation below passed all included tests. No live account, consent, provider request, credentials, spending, actual slide body or handset was involved.

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.venv\Scripts\python.exe -m unittest test_pilot_google_slides_setup test_pilot_google_slides_provider test_pilot_google_slides_connection test_pilot_google_sheets_setup test_pilot_google_contacts_setup test_pilot_google_tasks_setup test_vance_google_slides_setup_launcher -q
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/google_slides_setup.py prototype/imperium/pilot/google_sheets_oauth.py prototype/imperium/pilot/google_sheets_setup.py prototype/imperium/pilot/google_contacts_setup.py prototype/imperium/pilot/google_tasks_setup.py prototype/tests/test_pilot_google_slides_setup.py ops/test_vance_google_slides_setup_launcher.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/google_slides_setup.py prototype/imperium/pilot/google_sheets_oauth.py
