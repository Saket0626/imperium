# Google Analytics exact-property and active-user read

**Status:** disposable, synthetic HTTP fixture verified; not a live connected Google Analytics account and no live consent or registration. Standard properties only; no paid GA360 upgrade or live provider request was made. Separate trusted owner-host admission is required before use.

## Contract

- Independently granted `openid`, `https://www.googleapis.com/auth/userinfo.email`, `https://www.googleapis.com/auth/analytics.readonly` only. Pin the stable Google subject, exact Analytics numeric account ID, and 1–20 known property IDs; no account/property discovery. Google UserInfo rechecks subject and verified email before and after the read, but it does not independently attest OAuth grant scopes or ownership. Trusted admission must establish exact scope provenance from its own OAuth exchange; no reused Gmail/Workspace/Pilot token, no refresh token, personal token or service account fallback.
- Exact `accounts.get` and `properties.get` with fixed field masks verify the property is an ordinary, standard, untrashed direct child of the same admitted account and property metadata unchanged around the read. Access does not prove ownership, administrator role, actual data completeness, or recipient authorization.
- A separate reviewed report allows only `activeUsers`, a provider-defined metric, with zero dimensions, one explicit absolute date range of 1–31 completed days in the property timezone, one aggregate row, and no filters or events. It uses fixed read-only `runReport` POST semantics, not an external mutation. The server timezone is rechecked against property timezone before and after; nonempty sampling/truncation, thresholding, schema restrictions, other-row loss or empty reason, missing/wrong/extra rows, type mismatch or currency/zone mismatch is uncertainty, not a zero. Count remains an exact decimal string (no JS floating-point rounding). Provider results reflect processing as retrieved and may change.
- Both operations require authenticated normal local Studio and independent exact owner review. A provider read cannot send, edit, infer individual visitors, import to the model, or be retained. Only the generic verification audit persists; the transient result closes on context changes and is not available to follow-up model prompts. Disconnect fences pending work and erases the grant independently of other connections. Local disconnect does not claim external token revocation.

## Local admission preparation

Use only a separately eligible existing OAuth client and informed consent after owner approves access; read-only scope can still access many GA properties outside the local allowlist, so the connector hard-pins exact IDs and is not a general credential broker. No actual grant was acquired. API project enablement, eligible account membership and consent-screen requirements remain external dependencies. Standard Data API quotas apply; the pilot does not authorize a subscription, billing change or increased API allocation.

Ignored local profile (shape only):

```json
{"google_analytics":{"enabled":true,"expected_subject":"<verified Google subject>","expected_analytics_account_id":"<numeric account ID>","account_context":"analytics-readonly-oauth","metadata_retention":"transient-only","encryption_key_env":"VANCE_GOOGLE_ANALYTICS_ENCRYPTION_KEY","operations":["analytics.property.get","analytics.active_users.get"]}}
```

The key is a separate existing protected Fernet key sourced by the owner launcher; no keys or tokens in source/config. The trusted-host grant store accepts only exact subject, account ID, property IDs, exact scopes, expiring bearer token and expiry; use encrypted store CAS and independent local revocation rather than copying any prior provider grant.

Studio saved-property chooser prepares a metadata review. For the distinct report type use the literal request, replacing example ID and dates with an explicitly admitted property and completed range:

`Read Google Analytics active users for property ID "123" from 2026-10-01 through 2026-10-31`

No report is dispatched simply by opening either guide or chooser.

## Official references (checked 2026-11-30)

- [Admin accounts.get](https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1beta/accounts/get), [account resource](https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1beta/accounts)
- [Admin properties.get](https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1beta/properties/get), [property resource](https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1beta/properties)
- [Data API runReport](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport), [response metadata](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/ResponseMetaData), [schema](https://developers.google.com/analytics/devguides/reporting/data/v1/api-schema), [quotas](https://developers.google.com/analytics/devguides/reporting/data/v1/quotas)
- [Google OIDC](https://developers.google.com/identity/openid-connect/openid-connect)

## Repeatable tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_google_analytics*.py' -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe ops/test_voice_studio_google_analytics.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/google-analytics-browser-proof-new
```

## Recorded fixture evidence

- Adapter 5/5 unittest methods passed (multiple account, target, identity, date, loss, thresholding, sampling, truncation, schema and scope negative cases).
- Reviewed workflow 3/3 passed, connection directory 5/5 passed, registry 3/3 passed and isolated launcher minimizer 1/1 passed (`ops/test_google_analytics_owner_profile.py`).
- Actual disposable authenticated Chrome `.vance/google-analytics-browser-proof-a/report.json`: two independently approved workflows, six exact metadata GETs and six exact GETs around one read-only aggregate POST, no provider call before review, no model or live provider calls, exact decimal `9007199254740993` transiently displayed, desktop and mobile, no raw literal in SQL/storage or reasoning history, owned browser verified closed. Synthetic fixture count exercises precision, not a real business metric.
