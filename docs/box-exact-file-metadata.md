# Box - independently admitted own file metadata

## Current documented requirements (November 30, 2026)

- [Box OAuth scopes](https://developer.box.com/guides/api-calls/permissions-and-errors/scopes) documents application scope `root_readonly` and exact `scope=root_readonly` on the user authorization URL. This is still broader than one file metadata read. No `root_readwrite`, manage-user/admin scope, service/app token, server-side as-user impersonation, refresh token or credential reuse. [OAuth 2.0 user authentication](https://developer.box.com/guides/authentication/oauth2) requires an independently registered user-consented application. [Token response](https://developer.box.com/reference/post-oauth2-token) documents expiry and downscoped `restricted_to` but does not document an ordinary access-token scope introspection field. Require independently trusted app configuration, exact requested/consented read-only OAuth grant and token issuance provenance; no runtime re-introspection or app-ID claim. [Box security guide](https://developer.box.com/guides/security) describes one-hour tokens, both user and token permissions, and potential enterprise admin authorization for apps. No actual owner/app eligibility assumed.
- [Get current user](https://developer.box.com/reference/get-users-me) confirms active user and enterprise representation and `is_platform_access_only` (App User). Request only exact identity fields and discard mini-name/login or enterprise name. Bind exact user ID and enterprise ID when configured; if explicitly no-reported-enterprise, require absent/null enterprise. The latter is not a privacy or organizational-isolation claim. Reject inactive, app user, wrong identity or enterprise drift.
- [Get file information](https://developer.box.com/reference/get-files-id) supports exact `/2.0/files/{file_id}` and selected fields. [File (Mini) schema](https://developer.box.com/reference/files-resources#file-mini) includes ID/type/name/etag/sequence/hash/version; mini metadata may be returned even though not requested. The file reference documents `owned_by`, `item_status`, `size` int64 and `modified_at`; require exact active file ID and `owned_by.id` equal to the authenticated user. Mini hashes/version and user names/email are discarded. No shared links, path collection, description, content, preview/download, versions, metadata templates, people lists, folder discovery, search or writes. The ownership check is provider-reported eligibility, not proof of privacy, exclusive access or legal ownership.
- [Free developer plan](https://developer.box.com/guides/getting-started/free-developer-plan) describes no-cost developer prototyping with OAuth API access, 10GB storage and 250MB upload limit, with some paid-only APIs. [Rate limits](https://developer.box.com/guides/api-calls/permissions-and-errors/rate-limits) documents approximately 1,000 general API calls per minute per user, discretionary contention limits and licensed monthly API allocation on Business accounts. These calls can count towards licensed usage, so actual owner/account cost and entitlement must be approved before live access; no spend, upgrades, extra capacity or repeated polling. Only three fixed selected-field GETs per independently reviewed read. Rate-limit response fails closed, no automatic retry.

**Evidence: actual disposable local HTTP fixtures and authenticated Chromium, not a live connected Box account.** No registration, consent, actual account access, credential acquisition, customer data or expenditure. Real eligible app, account consent, documented exact scope/expiry provenance and provider policy/data handling remain prerequisites.

## Read contract

- Independent `box-read` namespace, `box.file.get` operation, up to 20 pre-admitted exact opaque numeric-string file IDs, one current normal owner review per read. Only `root_readonly` and trusted user OAuth grant; protected finite access token with remaining lease at most one hour. Explicit exact subject and enterprise ID or configured no-reported-enterprise. No token scope fallback or inference from successful GETs.
- Fixed sequence GET `https://api.box.com/2.0/users/me?fields=id,type,status,enterprise,is_platform_access_only`; exact file GET `/2.0/files/{id}?fields=id,type,name,size,modified_at,owned_by,item_status`; repeat current-user GET. Bearer header only, no As-User, BoxApi/shared-link auth, redirects, arbitrary URL, cookies, proxies, retries or external writes; each bounded response rechecks local grant and review. Current user active/non-App User and enterprise pins must agree both times; exact returned active file and owner user must match. Reject unexpected non-mini payload. All copied nested mini metadata is discarded, never traversed or retained.
- One-use transient name, exact byte size as decimal string (no int64-to-JavaScript floating point rounding), UTC modification timestamp normalized from the provider's offset. Title is bounded untrusted literal; obvious credential/email/phone/link markers withheld, not comprehensive PII detection. No file body, download, URL, ownership/recipient authority or automatic import. Ordinary messaging, model, browser storage, durable results and memory do not receive imported metadata. Generic durable receipt reports only provider/operation/verification/retrieval and `provider_metadata_persisted=false`; owner-authored exact target pin is retained for review and masked from reasoning.
- Local removal fences queued/pending reads and transient presentation, erases independent encrypted credential payload and records tombstone. Does not establish provider-side token revocation or uninstall, which remains a distinct live owner-authorized operation.

## Ignored owner profile (requirements only)

```json
{
  "box": {
    "enabled": true,
    "expected_subject": "<verified numeric Box user ID string>",
    "expected_enterprise_id": null,
    "account_context": "oauth-user",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_BOX_ENCRYPTION_KEY",
    "operations": ["box.file.get"]
  }
}
```

Choose the actual verified numeric enterprise ID string when one is reported; explicit null only if no enterprise is reported. The key must be present even when null. `BoxConnectionStore.publish` is trusted-host grant publication, not a consent or OAuth authenticator. Real setup must separately establish an eligible registered OAuth 2.0 app with only `root_readonly`, exact user approval/provenance and actual token expiry, account context and exact owned file pins. No live OAuth wizard yet; do not paste credentials in raw config/chat/browser forms. An expired or changed local grant fails closed.

## Reproducible verification

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_box_provider.py -v
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_box_workflow.py -v
.venv\Scripts\python.exe -m unittest discover -s ops -p test_box_owner_profile.py -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_connection_directory.py -v
.venv\Scripts\python.exe ops/test_voice_studio_box.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/box-metadata-browser-proof-new
```

4 isolated real local HTTP tests passed, including exact three GETs, int64 exact byte size and offset UTC, 19 negative provider response variants, 5 invalid local grant/target/expiry dispatch variants, 7 invalid publications, no-reported-enterprise acceptance and mismatch rejection, payload-free local revoked tombstone. 5 integrated owner-review workflow, 2 profile (including explicit no-reported-enterprise pin), 3 registry and 5 directory cases passed. Actual authenticated disposable Chromium .vance/box-metadata-browser-proof-20261130/report.json passed all five stages: requirements guide, exact masked chooser, no network before explicit review, exactly three selected-field GETs, literal desktop/mobile temporary metadata preserving exact fixture int64 size 9007199254740999 bytes and normalized UTC time, no model/SQL provider metadata/browser storage, transient/session close and strict owner-browser cleanup. Zero live provider calls/spend.
