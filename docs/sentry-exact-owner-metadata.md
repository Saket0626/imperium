# Sentry exact owner-organization metadata and accepted error aggregate

**Status:** independent fixture-only read contract. No actual Sentry account, OAuth registration/consent, external token requests, production data or paid access. No collection of issue, trace, event, vulnerability, project authentication or security settings.

## Exact read contract

- Trusted independently consented Sentry OAuth user authorization code exchange, scoped to exactly one selected organization, and only `org:read`. Pin exact numeric subject, organization ID, distinct app client ID, `us` or `de` region and zero to 20 known project IDs. An app, PAT or organization token is not interchangeable with a trusted user OAuth grant; no token acquisition/refresh or grant reuse. Current-credentials API independently reports current subject and actual exact scope, but cannot alone prove the original OAuth client or token type; those remain trusted exchange provenance.
- Fixed global `GET https://sentry.io/api/0/` requires version 0, exactly one actual `org:read` scope, exact current active, nonsuspended, nonstaff, nonsuperuser user ID. The documented raw self response contains email/profile/preferences; discard those immediately, no storage, display, model input or recipient authority.
- Fixed selected regional `GET /api/0/organizations/?owner=true&query=id:<admitted-id>&per_page=1`. Sentry documents `owner=true` as restricting results to owned organizations and `id` query filter; the OAuth flow itself limits to its selected organization. Require one exact active organization, exact region and a documented closed previous/next `Link` pagination header (`results=false` on both), never follow any URL or cursor. Project/member/navigation inventory is not requested. Provider raw details such as organization links and flags are discarded, only title and creation UTC projected. This is provider-reported owner-filtered access, not independent legal ownership or authority to mutate.
- **Separate exact review** for a known independently admitted project and one completed UTC date. Only fixed regional `GET /api/0/organizations/{id}/stats-summary/` with `project=<exact numeric ID>`, `category=error`, `outcome=accepted`, `field=sum(quantity)`, `interval=1d`, explicit UTC midnight start and inclusive 23:59:59 end. Exact echoed start/end, exactly one project with exact ID, exactly one error-category result, explicit nonnegative integral accepted count, matching aggregate quantity and zero other reported outcomes/dropped values. If any part is unavailable, missing, mismatched or ambiguous, fail closed without inferring zero. Preserve exact int64 decimal string for JS. Provider-reported accepted error ingestion only as retrieved, not all runtime errors, an incident determination, vulnerability assessment, or guaranteed immutable counts. Sentry can include default/security categories in its documented `error` aggregate; no incident details are retrieved or inferred.
- Current actor/scope and owner organization proof bracket each read. No raw `/projects/{org}/{project}/` metadata endpoint (official schema includes securityToken and settings), issue/events/traces/logs, DSNs/keys, source code, payloads, vulnerability assessment, memberships, organization discovery, broad filters, writes or model ingestion. Only transient authenticated owner display; durable generic audit records verification without provider data. The owner-authored review args remain local approval history; model history masks exact IDs. Local independent disconnect erases the encrypted grant, fences pending actions and does not alter other connections. It is not provider-side token revocation.

## Setup preparation

The existing Sentry Developer free plan is documented, but current account/organization eligibility, registered independent OAuth app, consent, region and quota access must be confirmed before any live admission. No registration, trial, billing change, new consent or external traffic has been authorized or performed. Rate limiting is terminal uncertainty for the reviewed read; no polling, retry or automatic quota increase. Ignore all raw links and use only pinned official host constants.

Ignored local shape only:

```json
{"sentry":{"enabled":true,"expected_subject":"<numeric Sentry user ID>","expected_organization_id":"<exact organization ID>","client_id":"<distinct OAuth client ID>","region":"us","account_context":"oauth-org-scoped","metadata_retention":"transient-only","encryption_key_env":"VANCE_SENTRY_ENCRYPTION_KEY","operations":["sentry.organization.get","sentry.error_count.get"]}}
```

The local protected grant store accepts only the trusted exact user/org/client/region/scopes, known project IDs, expiring bearer token and expiry. No credentials in config or chat. The already admitted saved organization chooser prepares but does not dispatch metadata. The exact project aggregate is separately typed and reviewed:

`Read Sentry accepted error count for organization ID "123" project ID "456" on 2026-10-01`

## Official sources checked 2026-11-30

- [OAuth and organization scoping](https://docs.sentry.io/api/auth/), [permissions and scopes](https://docs.sentry.io/api/permissions/), [current credentials](https://docs.sentry.io/api/users/retrieve-the-current-credentials/).
- [Owner-filtered organization query](https://docs.sentry.io/api/users/list-your-organizations/), [pagination](https://docs.sentry.io/api/pagination/), [regional API base domains](https://docs.sentry.io/api/).
- [Organization aggregate by project](https://docs.sentry.io/api/organizations/retrieve-an-organizations-events-count-by-project/), [rate limits](https://docs.sentry.io/api/ratelimits/), [free Developer plan availability](https://sentry.io/solutions/ai-observability/).
- [Rejected raw project endpoint schema](https://docs.sentry.io/api/projects/retrieve-a-project/) documents sensitive securityToken and settings; VANCE never calls it.

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_sentry*.py' -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s ops -p test_sentry_owner_profile.py -v
.venv\Scripts\python.exe ops/test_voice_studio_sentry.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/sentry-browser-proof-new
```

## Recorded evidence

- Real disposable HTTP provider four test methods passed, including current actual scope and user identity, exact owner org/region/closed `Link`, malformed/ambiguous windows/project/outcomes/count/coverage and invalid/revoked grants. Wrong owner/scope/expired target and unexpected project or issue-shaped payload cannot publish verification.
- Reviewed workflow three tests passed, registry 3/3, connection directory 5/5, protected launcher profile 1/1, PowerShell parse and new-file Ruff passed. Independent local revocation fences dispatch and preserves peer grant.
- Actual authenticated desktop/mobile Chromium `.vance/sentry-browser-proof-a/report.json` passed: first four exact GETs for organization metadata, then five exact GETs for a separately approved bounded aggregate; no HTTP before review, model calls or live provider requests. Temporary literal title and exact decimal `9007199254740993` accepted-event fixture; explicit caveat not all errors, no vulnerability claim. No raw provider data persisted in SQL/history/storage and owned browser closed. Synthetic counts only, not production traffic.
