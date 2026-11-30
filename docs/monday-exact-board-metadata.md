# monday.com - independently admitted own private board metadata

## Current documented requirements (November 30, 2026)

- [OAuth and permissions](https://developer.monday.com/apps/docs/oauth) requires app registration, explicit user scope consent and exact OAuth redirect. [OAuth 2.1](https://developer.monday.com/apps/docs/oauth-2-1) is the new-app flow, with S256 PKCE, access/refresh token rotation and access token response containing scope, region and expiry. The legacy OAuth 2.0 non-expiring token and personal API tokens are not admitted. The official OAuth server metadata describes token and revocation endpoints, but no current token scope/client introspection is documented. Scope and actual app/token expiry provenance must therefore be independently established during future trusted authorization; no claim of runtime scope introspection, JWT signature verification or app identity from GraphQL. No token JWT payload is decoded as proof.
- [Me query](https://developer.monday.com/api-reference/reference/me) requires `me:read` and identifies the authenticated actor. [User entity](https://developer.monday.com/api-reference/reference/users) and [release notes](https://developer.monday.com/api-reference/docs/release-notes) document the scalar `account_id`, `status` and `is_deleted` introduced in 2026-07, replacing legacy enabled/pending fields in 2026-10. The connector uses these exact selected scalar fields, no nested account/profile or broader `users:read` scope. Only `status=ACTIVE` and `is_deleted=false` accepted. [Version docs](https://developer.monday.com/api-reference/reference/version) document the exact `version { value }` query result. [Version 2026-10 current](https://developer.monday.com/api-reference/changelog/2026-10-is-now-the-current-api-version) identifies the current API release. Pin `API-Version: 2026-10` and verify the returned value each query, never use the floating current alias or legacy schema fallback.
- [Board reference](https://developer.monday.com/api-reference/reference/boards) requires `boards:read` and documents exact `ids`, `board_kind`, `state`, `limit`, selected `id`, `name`, `type`, `updated_at`, direct `owners` and `team_owners`. Require exactly one matching active private actual board with the expected single direct owner and empty team-owner set. This does not prove there are no subscribers or establish privacy/legal ownership. The broad OAuth board-read scope would permit other board content; host restrictions deny all other queries. Owner IDs are selected only to prove eligibility; no owner names, subscriber/membership lists or people/profile reads.
- [GraphQL authentication](https://developer.monday.com/api-reference/docs/authentication) and current OAuth 2.1 docs require the fixed `https://api.monday.com/v2` POST with the Bearer token. POST carries only one of two closed GraphQL query payloads, never a mutation, arbitrary GraphQL, query from a model/user, search, or traversal. Provider HTTP 200 may contain GraphQL errors; partial/error-bearing responses are never verified.
- [API overview](https://developer.monday.com/api-reference/) describes free developer-account testing, and [rate limits](https://developer.monday.com/api-reference/docs/rate-limits) list a 200 daily call limit for Free, 1,000 Standard/Basic, 10,000 Pro/Trial and 25,000 Enterprise, with complexity/minute/concurrency and other limits. Only three bounded fixed query calls per reviewed read, no polling, paid add-on, upgrade, retry/expansion or entitlement assumption. Actual owner plan and app admission remain unverified.

**Evidence: disposable local HTTP fixtures and authenticated Chromium, not a connected monday.com account.** No registration, auth code exchange, live consent, actual owner data, real provider API calls, expenditure or app publication. Actual account/app entitlement, provider policy, applicable data handling and explicit consent are prerequisites.

## Reviewed exact read contract

- `monday-read` independent namespace, `monday.board.get` operation. Exact current owner review of one pre-admitted immutable opaque numeric-string board ID (up to 20 saved pins). Independent expiring OAuth 2.1 access token, exactly `me:read` and `boards:read`, expected user/account pinned. No personal token, legacy token, refresh token, broad scopes or reuse. Local lease ceiling 24 hours and actual issuance expiry still required; docs caution lifetimes may change, so this is a restrictive local cap, not assumed provider lifetime.
- Read sequence: fixed identity query `query VanceMondayIdentity { me { id account_id status is_deleted } version { value } }`; exact board `query VanceMondayBoard($ids: [ID!]!) { boards(ids: $ids, board_kind: private, state: active, limit: 1) { id name board_kind state type updated_at owners { id } team_owners { id } } version { value } }`; repeat identity. Only exact `ids` variable with one reviewed ID; JSON POST to a fixed endpoint with Bearer header and version, no mutation/URLs/redirects/cookies/proxies, arbitrary query or model input. Response version and account envelope (if present) exact, active owner and direct ownership proof exact, same saved grant and review while receiving every bounded response. Reject unexpected, duplicate, missing, stale or partial GraphQL data. Both scopes are enforced at trusted local grant publication and dispatch; provider scope re-introspection is not available. Current identity and board data do not prove absence of unrequested remote token scopes.
- Only temporary literal title, provider-reported private and active classification, and UTC last-updated timestamp. Title is untrusted bounded text; obvious link/email/phone/credential markers withheld, not comprehensive PII detection. No board item/group/column/description, updates, views, members, subscriber info, URL, attachments, exports, inferred availability, write or recipient authority. Internal GraphQL proof metadata is discarded, no raw payload in ordinary chat/model/storage/memory/durable result. Generic durable receipt records provider/operation/retrieval and `provider_metadata_persisted=false` only. Owner-authored exact board ID remains for review, masked from reasoning.
- Local removal fences queued/pending and transient results, erases independent encrypted credential payload and leaves an audit tombstone. It does not verify provider revocation, which is a separately gated live action. No external mutation or public ingress.

## Ignored owner profile (requirements only)

```json
{
  "monday": {
    "enabled": true,
    "expected_subject": "<verified numeric user ID string>",
    "expected_monday_account_id": "<verified numeric account ID string>",
    "account_context": "oauth-2.1",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_MONDAY_ENCRYPTION_KEY",
    "operations": ["monday.board.get"]
  }
}
```

`MondayConnectionStore.publish` is a trusted-host boundary, not a consent authenticator. Real setup requires eligible registered newly scoped OAuth 2.1 app, verified token issuance and scope provenance, explicit authorization, actual token expiry and exact actor/account/board IDs. Local setup OAuth wizard not implemented. No credentials in config/chat/browser entry. Provider-specific setup, owner eligibility and revocation remain unverified.

## Reproducible verification

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_monday_provider.py -v
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_monday_workflow.py -v
.venv\Scripts\python.exe -m unittest discover -s ops -p test_monday_owner_profile.py -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_connection_directory.py -v
.venv\Scripts\python.exe ops/test_voice_studio_monday.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/monday-metadata-browser-proof-new
```

Three independent actual local HTTP/provider tests passed: exact closed query sequence and receipt, 19 response denial variants including HTTP-200 partial GraphQL errors, 5 invalid grant/target/expiry dispatch variants, 7 invalid trusted-publication variants and payload-free local revoke. 5 integrated owner-review workflow tests, 1 owner profile, 3 registry and 5 directory tests passed. Actual authenticated disposable Chromium .vance/monday-metadata-browser-proof-20261130/report.json passed all 5 stages: requirements guide; exact masked chooser and no HTTP before explicit review; exact identity, board and identity query-only POSTs; temporary literal desktop/mobile panel; no model/durable provider payload/browser storage; close and strict owned process cleanup. No live provider calls or spend.
