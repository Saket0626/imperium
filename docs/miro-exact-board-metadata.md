# Miro - independently admitted own board metadata

## Current documented requirements (November 30, 2026)

- [Miro REST OAuth introduction](https://developers.miro.com/reference/overview) describes explicit OAuth authorization-code consent, registered app/developer team and expiring (one-hour) versus non-expiring tokens. Require independent expiring user token only; no refresh token or non-expiring token retention. [Developer team](https://developers.miro.com/docs/developer-team) is an isolated app-testing environment (up to 3 boards and 5 collaborators), not a claim of production access or already configured account.
- [Scope reference](https://developers.miro.com/reference/scopes) lists `boards:read` for all plans, including Free. This grants access to much broader board data, members and items than this connector; VANCE deliberately allows exactly one board metadata endpoint. No `boards:write`, identity/organization/enterprise scopes or content fetch. Actual owner eligibility, app installation permission, separately scoped OAuth consent and data policy remain live prerequisites.
- [Access token context](https://developers.miro.com/reference/get-access-token-context) provides authenticated current token user, team, creator and scope information via GET `/v1/oauth-token`. [REST migration guide](https://developers.miro.com/docs/rest-api-reference-guide) identifies this as the replacement for fetching the current authorized user. [Official Miro OpenAPI specification](https://github.com/miroapp/api-clients/blob/main/packages/generator/spec.json) corroborates opaque string IDs and scopes array. The context schema does not provide a documented signed client ID or expiry field; no such claim is made. Independently trusted app-specific grant provenance and actual finite expiry are required; the adapter rechecks the exact current user, creator, team and `boards:read` scope before and after work. The organization object may be returned; no organization entitlement inferred or inspected.
- [Get specific board](https://developers.miro.com/reference/get-specific-board-1) documents GET `/v2/boards/{board_id}`, `boards:read` and Level 1 rate. The OpenAPI BoardWithLinksAndLastOpened, UserInfoShort, BoardMember and Team schemas specify exact opaque `id`, board `owner`, `currentUserMembership`, team, title, UTC creation/modification fields and additional raw descriptions, identity/picture/link/policy information. The fixture requires the optional identity/time fields to be present, exact board owner and current member ID/role (`owner`) and exact team; otherwise decline verification. The check does not establish board privacy, legal ownership or permission to use data as execution authority.
- [Rate limits](https://developers.miro.com/reference/rate-limiting) document per-user/app credit quotas, Level 1 at 50 credits and a 100,000-credit/minute global quota. No higher plan/limit assumed or acquired. Only three GET requests per separately reviewed read. Throttling returns sanitized failure; no automatic retry or polling. No actual entitlement checked.

**Evidence: disposable local fixture only, not an actual connected Miro account.** No account or application registration, token exchange, live consent, real provider API call, customer data, expenditure or upgrade. No consumer app publication claimed. Developer/provider terms and actual data handling/consent remain required before any live installation.

## Exact read contract

- `miro-read` namespace, `miro.board.get` operation. Independently admitted explicit account/subject/team and up to 20 exact opaque supported board IDs, including URL-safe Base64 padding (`=`). Known IDs only; no links, search, list or aliases. Exact expiring-user OAuth scope `boards:read` only. Local finite lease at most one hour and protected per-provider grant; no refresh or non-expiring token fallback.
- Owner must explicitly review one exact admitted board in the current authenticated normal Studio session. Fixed GET `https://api.miro.com/v1/oauth-token`, then `https://api.miro.com/v2/boards/{exact percent-encoded ID}`, then repeat token context. Bearer header only, bounded response/deadline, no redirects, arbitrary URLs, proxies, cookies, automatic retry or writes. Recheck local grant/review while receiving each response. Exact user, creator, team and only the scope must agree; board ID, owner, current user membership owner and team must all agree. Unexpected body/item fields refused. The only projected content is title and UTC created/modified times.
- The provider response necessarily includes unselected raw metadata; description, links, policy, project, picture, names of people, team/org names, last opened data and other nested fields are discarded. Never follow or show URLs or retrieve items/content, members, export, comments or edits. Literal bounded temporary title (obvious credential/email/phone/link markers withheld, not comprehensive PII detection). No provider-derived ordinary chat, model, browser storage, indexing, imported memory or durable payload. The checked ownership role does not establish privacy, legal ownership or downstream recipient/write authority.
- Owner-authored exact ID remains in the review record but is masked from reasoning. Durable generic receipt: verified operation/provider/retrieval time and `provider_metadata_persisted=false`. Local removal retires pending reads and transient response, clears independent encrypted payload, tombstones revision; does not revoke actual provider app or token. Provider-side revocation is a separately gated live operation.

## Explicit setup gate

Studio shows requirements, not a live OAuth wizard or credential form. A future trusted host can configure the ignored owner profile with verified pins:

```json
{
  "miro": {
    "enabled": true,
    "expected_subject": "<verified Miro user ID string>",
    "expected_team_id": "<verified Miro team ID string>",
    "account_context": "expiring-user-oauth",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_MIRO_ENCRYPTION_KEY",
    "operations": ["miro.board.get"]
  }
}
```

The launcher retains those nonsecret pins only and requires independent protected key material, rejecting peer-equivalent keys. `MiroConnectionStore.publish` is trusted host publication and not a consent or token-provenance authenticator. A real setup would require eligible registered app, actual consent with exactly this scope, independently reviewed expiring user-token origin and actual expiry, exact account/team and targets, provider-specific auth verification and revocation. Not performed here. No token/secret should be pasted in config, chat or a browser form.

## Verification

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_miro_workflow.py -v
.venv\Scripts\python.exe -m unittest discover -s ops -p test_miro_owner_profile.py -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_connection_directory.py -v
.venv\Scripts\python.exe ops/test_voice_studio_miro.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/miro-metadata-browser-proof-new
```

5 workflow tests passed, including 15 negative provider-response variants and 7 invalid grant-publication variants, exact local scope/expiry/target rejection, wrong review digest, independent revocation and payload-free revoked tombstone. 1 owner-profile, 3 registry and 5 directory tests passed. Actual authenticated disposable Chromium .vance/miro-metadata-browser-proof-20261130/report.json passed all 5 stages: requirements guide and masked exact chooser with no HTTP before review; identity GET, exact percent-encoded board GET, identity GET; temporary literal desktop/mobile metadata; no model/durable provider payload/browser storage; closed transient and session; strict owned Chromium closure. No live provider calls or spend.
