# Google Sheets: isolated read contract (fixture evidence, not connected)

Google Workspace's existing Drive metadata and Docs grant does not authorize Google Sheets. The separate read adapter, protected manager, exact reviewed dispatch, local setup flow and Activity projection are implemented. Google Sheets is a separately configured directory card, not a claim of authorization or live reachability. No real credentials, provider call, or expenditure were used. The current owner's actual Sheets connection remains unadmitted.

## Narrow contract

- Namespace `google-sheets-read`: only `openid`, `userinfo.email`, and `https://www.googleapis.com/auth/spreadsheets.readonly`. The separate host-attested grant binds exact subject, account, revision, admission epoch, token expiry and an explicit allowlist of 1–20 spreadsheet IDs. No Drive grant, Docs grant, write-capable Sheets scope, inferred file IDs or token substitution admits a read. Google's Sheets scope grants spreadsheet-file access, not tab-specific or individual-file restriction; VANCE's allowlist is an additional application limitation, not a claim that OAuth enforces it.
- Literal requests: `Read Google Sheets metadata for spreadsheet ID fixture-sheet-42` or `Read Google Sheets spreadsheet ID fixture-sheet-42 sheet "Budget 2026" range B2:D5`. Exact finite A1 rectangles only; explicit quoted title, never a named range, URL, implicit first tab, whole row/column, multiple ranges, or model inference. 40 rows, 12 columns and 200 cells maximum per read. An exact single-cell range is permitted.
- Fixed official identity GET and Sheets `spreadsheets.get` GET. No redirects, request bodies, cookies, writes, arbitrary URLs, or retries. Identity checked before and after; current host authorization and unchanged separate grant checked before and after each request and while streaming the bounded response. 256 KiB per response, finite 45-second operation deadline, bounded connect/read timeouts. These are fixture-proven wrapper bounds, not a production availability SLA.
- Metadata mask retrieves exact file ID, title, optional locale/time zone, tab IDs/titles/types/hidden flags/dimensions. Up to 256 provider tabs accepted; first 24 shown, omitted count explicit. No grid data. Range preflight matches the exact literal title and verifies GRID type, stable numeric sheet ID and bounds. Data-source and object sheets do not use this read path. A second GET uses only the selected single quoted range and `userEnteredValue`; returned file, exact sheet metadata and GridData start offsets, row and column extent must match. Missing cell entries are reported as **no returned entered value**, not proven blank/displayed blank.
- Values are typed text, finite numbers, booleans or formula source strings; formula text, links and instructions are inert. The wrapper never evaluates or follows them and requests neither effective nor formatted values. Google can calculate its own spreadsheets independently; this contract does not claim to disable Google's computation. Entered dates/times may be numeric serial values and are not silently formatted or interpreted. Text cap 1,000 characters per cell, 12,000 per response projection. Retained and observed lengths, formula count and truncated-cell count are explicit. A malformed/oversized/ambiguous response fails rather than substituting a model guess.
- Each validated receipt ties the account, subject, namespace, connection revision, admission epoch, exact file and range/sheet to UTC retrieval and SHA-256 of raw metadata/grid response bytes. These are local provenance, not a vendor signature or guarantee of a revision-pinned atomic snapshot. Metadata/read can race; selected stable sheet and dimensions are rechecked, and actual cell contents are only as returned by that specific grid GET. The natural receipt renderer verifies structural counts and range alignment and does not repeat titles, cell text, or formula contents into model prompts. Future Activity should show escaped literal values, not execute them, with partial/truncated indicators.

## Official API record

Reviewed official documentation on 2026-11-27:

- [Sheets OAuth scopes](https://developers.google.com/workspace/sheets/api/scopes): separate sensitive spreadsheet read-only scope; Sheets scopes apply to the spreadsheet file and cannot restrict a particular sheet/tab.
- [`spreadsheets.get`](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/get): fixed GET, field masks, specified ranges, field mask takes precedence over `includeGridData`.
- [A1 notation and sheet IDs](https://developers.google.com/workspace/sheets/api/guides/concepts): distinguish sheet references from named ranges; sheet ID identifies the tab.
- [Sheet resource and GridData](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/sheets): zero-based grid data offsets and ordered row data; data-source sheets have different range behavior.
- [CellData](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/cells): user-entered, effective and formatted values are separate fields.
- [ExtendedValue](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/other): typed string/number/boolean/formula values.
- [Desktop OAuth 2.0](https://developers.google.com/identity/protocols/oauth2/native-app): installed application client, browser consent, loopback redirect, PKCE, scope/token exchange.
- [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect): authenticated UserInfo and stable subject identity.

## Protected admission and local consent

`SheetsConnectionStore` uses the existing protected external-read lifecycle with a **separate** SQLite namespace, key and encrypted subject/token/allowlist. Publication is a journal-fenced CAS (pending state unreadable; explicit recovery when interrupted); expiry, changed admission epoch, revocation and stale revision prevent reads. The generic host registry must enforce key independence from Google/Workspace. Sanitized status contains no subject, token or admitted file ID.

The separate `google_sheets_oauth` and `google_sheets_setup.setup_owner_sheets` are owner-local setup components, not action tools. No initial or replacement consent is implicit. The registered namespace and matching protected manager and owner journal must exist before setup can start, and the normal owner-worker exclusion lock must be available.

1. Supply a distinct Google Cloud desktop OAuth client file for Sheets, absolute local path outside Git. Enable the Sheets API and appropriate testing/consent configuration in the intended project. Do not reuse the Gmail/Calendar or Workspace client/grant; do not enable billing or make a purchase. Actual account access, project configuration and scope verification remain prerequisites, not fixture evidence.
2. Select the intended Google email and exact spreadsheet IDs (at most 20). Local initial review shows intended account, IDs, scope set and replacement status. The browser requests only the separate Sheets identity/read scopes, online access and an interactive consent prompt. It binds an ephemeral IPv4 loopback callback, random state, single-use code verifier and S256 challenge. The callback is cleaned to a static local completion path; code, verifier, token and authorization URL are not printed. The fixed token POST is bounded, does not follow redirects, and will not accept a missing/extra scope, invalid expiry or unexpected refresh token.
3. Authenticated UserInfo must confirm the selected email is verified and return the same stable subject; all exact selected files must return matching metadata (not cell contents). Review the exact subject/email/file IDs and expiry locally. Only explicit final acceptance proceeds; the same identity and file checks repeat before final CAS publication. A connected grant cannot be replaced without the explicit replacement option. A current previously admitted subject cannot silently change.
4. This limited online access expires with the access token. No refresh or background consent is implemented, and revocation is local (tombstone + journal retirement), not a claim of remote OAuth credential revocation. Provider-side consent withdrawal can be done through Google's own account settings if separately desired. Cancelled final review does not save a grant; the provider authorization may already have been given. A completed local setup proves identity/file metadata access, not a verified range-content read.

The owner-local wrapper uses the existing private owner config and DPAPI secret location. For an explicitly enabled Sheets profile, the config would include the following **placeholders** (do not copy actual secrets into Git):

```json
"google_sheets": {
  "enabled": true,
  "operations": ["sheets.metadata.get", "sheets.range.read"],
  "encryption_key_env": "VANCE_GOOGLE_SHEETS_ENCRYPTION_KEY",
  "client_secrets_file": "C:\\private\\vance-sheets-desktop-client.json"
}
```

Use the intended account and exact file IDs, closing Studio first. Only on genuinely new empty Sheets state, include `-InitializeEncryptionKey` to generate a new independent key in the existing protected Windows CurrentUser DPAPI location. The wrapper refuses initialization if the key or existing state is present; use the existing original key for reconnects. Do not reuse another provider key or client file.

```powershell
.\ops\vance-google-sheets-setup.ps1 -Config <local-config> -Account <owner-id> -SpreadsheetId <file-id> -ExpectedEmail <google-email>
```

For more than one exact ID provide the corresponding PowerShell array, not a broad scope. Use `-ReplaceExisting` for an intentional reviewed replacement (including an expired grant). Setup requires its same enabled, provisioned owner route and shared worker lock. The local consent callback is browser-only; no payment, public ingress, arbitrary network access or provider-wide discovery is required by the code. No grant is manually inserted or reused through an unrelated Google setup.

## Verification and integration status

Run from repository root (PowerShell):

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_google_sheets_setup test_pilot_google_sheets_provider test_pilot_google_sheets_workflow test_vance_google_sheets_setup_launcher test_pilot_google_workspace_provider
.vance/activity-env/Scripts/python.exe ops/test_voice_studio_google_sheets.py --output .vance/studio-google-sheets-fixture-new
```

Disposable loopback HTTP fixtures check the actual request path, method, exact query masks and range, no redirects/credentials in receipts, identity checks, separate scopes and allowlist, revocation and epoch changes, wrong sheet/file/grid offset, sparse values, typed formula vs literal, truncation, malformed/oversized responses and uncertain outcomes. Setup fixtures also exercise the actual local callback with a synthetic browser, S256 state/verifier binding, single fixed token POST, callback rejection/replay, scope/expiry rejection, encrypted independent grants, pending publication recovery, two owner reviews and two exact metadata checks, and final CAS race rejection. None of these is a Google live test.

2026-11-27 evidence: 26 Sheets-specific provider/setup/signed and local review/DPAPI launcher tests passed. An earlier 55-test combined peer and catalog regression passed. The actual muted headless Chromium proof completed in `.vance/studio-google-sheets-fixture-20261127-3/report.json` (local ignored artifacts). Its seven independent external-read grants were synthetic. It verified the static setup guide, wrong spreadsheet refused before model/provider, exact range presented and reviewed before dispatch, literal formula and markup rendered without evaluation, private offline context made zero provider/model calls and had no prior cell content, reviewed local removal erased previous result and left all peer grants unchanged, and a later real loopback Canvas read succeeded. Exactly four fixture Sheets GETs, no live provider calls, no carrier sends. The first two Chromium attempts had review-readiness timeouts; the third completed with a 30-second bounded UI wait, not a claim of a latency benchmark. The existing owner Studio PowerShell wrapper's six copied DPAPI fixture tests also passed, including Sheets-only and offline key exclusion.

Before the user's actual connection can be called complete: distinct configured desktop OAuth client, explicit owner consent with exact allowlist, and provider-backed metadata plus a synthetic-cell read under an admitted $0 account. Existing Google Workspace is left unchanged. Exact provider identity and permission cannot be inferred from these fixtures.

Combined package follow-up: the committed `a31dd3084046e7fc0ede261065d482edd853a61a` source snapshot built an offline isolated wheel with 224 byte-identical runtime paths. All 47 selected packaged checks passed, including the Sheets provider, protected setup, workflow and launcher; the archived deterministic V8 controls/voice-wire fixture also passed. No new provider call or consent was made.
