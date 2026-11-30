# Google Search Console exact property and finalized web search aggregate

**Status:** disposable synthetic HTTP fixture and owner-local Studio verification only. No live account credentials, new consent, registration, external token calls, public ingress or spend. No claim of an account connection or complete web traffic.

## Exact reviewed read contract

- Separate trusted OAuth provenance with only `openid`, `https://www.googleapis.com/auth/userinfo.email` and `https://www.googleapis.com/auth/webmasters.readonly`; pin one verified stable Google subject and 1–20 exact known canonical site properties. Supported identifiers are lowercase ASCII Domain properties (`sc-domain:example.com`) or root HTTPS URL-prefix properties (`https://example.com/`) with bounded DNS-label grammar. Path prefixes, HTTP, credentials, ports, IP literals, wildcards, queries, fragments and noncanonical identifiers are unsupported. Identifier is an exact percent-encoded path component sent only to Google's fixed API; never a website to visit. No acquisition or discovery of properties or URLs.
- Current exact OIDC UserInfo and exact `sites.get` verify the current Google subject, verified email and same target with provider-reported `siteOwner` or `siteFullUser` before/after both operations. Restricted, unverified, absent, wrong or changed access fails. Email verification is not permission. Google's reported access does not independently establish legal ownership or recipient authority. Scope provenance must come from a separately trusted OAuth grant exchange; UserInfo alone does not attest grant scopes. No higher-scope, service-account, Gmail, Calendar, Analytics or Drive token reuse.
- A separate owner review may query one explicitly chosen completed Pacific (`America/Los_Angeles`) day. Fixed `searchAnalytics/query` read-only POST has equal start/end date, no filters, empty dimensions, `type=web`, `aggregationType=byProperty`, `dataState=final`, `rowLimit=1` and `startRow=0`. Only an undimensioned exact single row with correct property aggregation, no partial/unknown metadata, and nonnegative integral provider-reported clicks and impressions within exact double precision is accepted; CTR/position are validated then discarded. No absent-row zero, page/query/device/location results, participant, visitor IDs, URL inspection, indexing, exports, background discovery, writes or pagination.
- **The returned counts are only Google's provider-reported finalized aggregate as retrieved. They are not all web traffic, and Google does not guarantee complete data.** Google documents internal API limits and potentially dropped page/query breakdowns; the undimensioned property aggregate avoids page/query breakdown loss, not every provider limitation. Data normally takes 2–3 days to become available; a completed day alone does not guarantee data. A no-row, nonfinal/incomplete metadata, unexpected response shape, unsafe/contradictory count or failure is an uncertain/unverified result, not zero. No completeness or immutable historical truth claim.
- Each operation is an authenticated normal Studio exact independent review. No model call, follow-up data access/import, provider-derived data in SQL or durable metadata. The transient panel exposes only permission/property kind or the bounded aggregate with explicit limitation. Review args retain only the owner's requested identifier/date under the existing local approval history; they are masked from reasoning input. Local disconnect erases this independent encrypted grant and fences pending work; not a provider-side revocation claim.

## Setup preparation (not acquisition)

Existing eligible Google account, independent OAuth client and Search Console API enablement, authorized full-user or site-owner access and explicit informed scope consent are external dependencies. Search Console usage quotas apply. No actual consent, registration, pricing change or API enabling was performed. For local protected admission use the trusted-host external grant store with a separate Fernet key and exact scope/subject/property/expiry. Do not reuse or copy a token from another integration and do not paste any secrets into chat/config.

Ignored local shape only:

```json
{"google_search_console":{"enabled":true,"expected_subject":"<verified Google subject>","account_context":"search-console-readonly-oauth","metadata_retention":"transient-only","encryption_key_env":"VANCE_GOOGLE_SEARCH_CONSOLE_ENCRYPTION_KEY","operations":["search-console.property.get","search-console.performance.get"]}}
```

The saved property chooser prepares metadata only and never dispatches. The report is typed in the composer by selecting an explicitly admitted valid property and one completed Pacific day, then separately reviewing it:

`Read Google Search Console web performance for property "sc-domain:example.com" on 2026-10-01`

## Official references (checked 2026-11-30)

- [Sites resource](https://developers.google.com/webmaster-tools/v1/sites), [sites.get](https://developers.google.com/webmaster-tools/v1/sites/get).
- [Search Analytics query](https://developers.google.com/webmaster-tools/v1/searchanalytics/query), [getting performance data](https://developers.google.com/webmaster-tools/v1/how-tos/all-your-data), [usage limits](https://developers.google.com/webmaster-tools/limits).
- [Google OIDC](https://developers.google.com/identity/openid-connect/openid-connect).

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_google_search_console*.py' -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s ops -p test_google_search_console_owner_profile.py -v
.venv\Scripts\python.exe ops/test_voice_studio_google_search_console.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/google-search-console-browser-proof-new
```

## Recorded fixture evidence

- Adapter 5/5 methods passed (both Domain and root HTTPS properties, encoded fixed paths, exact payload, identity/permission/target and scope/expiry denial, invalid dates, missing/partial data, unknown dimensions and unsafe count denial).
- Reviewed workflow 3/3 passed, connection directory 5/5, registry 3/3, protected child profile minimization 1/1, and PowerShell owner launcher parsing passed. Independent revoke fences dispatch and preserves the peer grant.
- Actual authenticated disposable Chrome `.vance/google-search-console-browser-proof-a/report.json`: two independent reviews, four exact metadata GETs, four exact GETs around one read-only finalized search aggregate POST, no pre-review HTTP/model calls, literal exact safe-precision synthetic count `9007199254740989`, temporary desktop/mobile panels with incompleteness caveat, no provider literal in SQL/model history or browser storage, and strict owned child closure. The fixture count exercises decimal accuracy; it is not actual traffic.
