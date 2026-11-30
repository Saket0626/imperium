# Confluence Cloud - independently admitted own current-page metadata

## Official requirements (November 30, 2026)

- [Confluence OAuth 2.0 (3LO)](https://developer.atlassian.com/cloud/confluence/oauth-2-3lo-apps/) documents authorization-code app consent, registered callback, resource-level site-restricted versus account-level grants, and `GET https://api.atlassian.com/oauth/token/accessible-resources`. VANCE requires independently proven resource-level consent for exactly one site. A singleton resources response is not proof of consent type; trusted admission must establish provenance separately. Use fixed `api.atlassian.com/ex/confluence/{cloudid}/wiki/...` gateway only, never returned URLs. Compare exact site UUID, canonical atlassian.net site URL and scope pair; duplicate IDs/extra sites deny. No Jira grant reuse, app token or broader account-level authority.
- [Confluence scopes](https://developer.atlassian.com/cloud/confluence/scopes-for-oauth-2-3LO-and-forge-apps/) and [current user](https://developer.atlassian.com/cloud/confluence/rest/v1/api-group-users/#api-wiki-rest-api-user-current-get) document granular `read:content-details:confluence` for `GET /wiki/rest/api/user/current`. [Exact page endpoint](https://developer.atlassian.com/cloud/confluence/rest/v2/api-group-page/#api-pages-id-get) documents granular `read:page:confluence`. Both require the authenticated user's actual site/content permissions; scopes do not override access rules. The precise two-scope pair is broader than the host projection; future authorization must establish the actual exact pair and verify it is returned by accessible-resources. No implied broader permission accepted.
- [Confluence v2 OpenAPI](https://dac-static.atlassian.com/cloud/confluence/openapi-v2.v3.json) corroborates exact numeric path ID, returned opaque page ID, `ownerId` (nullable, not original author), current status/title/creation and current version metadata. `body-format` is optional, and BodySingle contains representations specifically requested. Omit body-format, explicitly disable all optional expansion flags, set current status only and `get-draft=false`; current version only. No historical versions, body, expansion, operations or traversal.
- Current-user endpoint returns the logged-in site's account ID and account type, not a documented `active` flag. Require exact known Atlassian account; reject explicit Guest/ExternalCollaborator; never claim an unsupported activation check. No query expansion, and unexpectedly expanded identity profile/personal-space data rejects verification. User identifiers, profile names/email, avatar, link and current site names are discarded.
- [Confluence API rate limits](https://developer.atlassian.com/cloud/confluence/rate-limiting/) documents point-based app quotas and bursts for OAuth apps (default global pool 65,000 points/hour; special per-tenant quotas vary from Free through Enterprise and require provider review). Five bounded GETs per reviewed page, no automatic polling, retries, quota acquisition or paid upgrade. No actual eligibility, scope entitlement or production capacity assumed.

**Evidence: disposable HTTP fixtures and authenticated Chromium, not a connected live Confluence account.** No registration, actual consent, provider calls, account access, expenditure or customer data. Real existing independent app, explicit approved resource-level consent, actual access/scopes/owner/page and appropriate current policy/data handling remain prerequisites.

## Exact reviewed read

- Independent `confluence-read` namespace and `confluence.page.get` operation. Up to 20 pre-admitted exact numeric page IDs as strings (positive int64 range), expected current Atlassian account ID, exact Confluence site UUID+canonical site URL, independent protected finite grant, exactly `read:content-details:confluence` + `read:page:confluence`. No broad token reuse, refresh token, API/PAT token, enterprise admin or Jira grant.
- Current authenticated normal owner explicitly reviews one exact admitted ID. Fixed sequence: GET `/oauth/token/accessible-resources`; GET `/ex/confluence/{cloudid}/wiki/rest/api/user/current`; GET `/ex/confluence/{cloudid}/wiki/api/v2/pages/{id}` with `status=current`, `get-draft=false`, `include-version=true` and include-labels/properties/operations/likes/versions/favorited-by-current-user-status/webresources/collaborators/direct-children all false, no body-format or historical version. Repeat identity then singleton resources checks. Bearer header only, bounded responses/deadline and local grant/review rechecks before/during/after each; no redirects, arbitrary URL, retries, cookies/proxies, expansion, list/search/attachments/content or write.
- Exact current owned page ID and valid space ID, `ownerId` exact authenticated user, creation/current-version time and version number. No actual page body: omit representation and reject any nonempty returned body representation or unrequested expanded collection. Version message and author, prior owner, space/parent IDs and returned URLs discarded. Title is bounded literal untrusted text with obvious credential/email/phone/link markers withheld (not comprehensive PII detection). Only title, UTC creation/current-version modification timestamps and current version number shown. This is not legal ownership, privacy, exclusive access or recipient authority.
- No imported data in ordinary chat/model/browser storage/durable results/memory. Generic durable verified receipt only provider/operation/retrieval and `provider_metadata_persisted=false`. Owner-authored exact page ID remains for review and is masked from reasoning. Local removal fences pending work and temporary presentation, erases independent grant payload and records tombstone; provider-side token revocation/uninstall is distinct and unverified.

## Ignored owner setup requirements

```json
{
  "confluence": {
    "enabled": true,
    "expected_subject": "<verified Atlassian account ID>",
    "expected_cloud_id": "<verified Confluence site UUID>",
    "expected_site_url": "https://<verified-site>.atlassian.net",
    "account_context": "site-restricted",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_CONFLUENCE_ENCRYPTION_KEY",
    "operations": ["confluence.page.get"]
  }
}
```

Studio shows requirements, not an OAuth wizard. The launcher preserves nonsecret identity pins only, protected independent key material and exact profile; rejects peer-equivalent keys. `ConfluenceConnectionStore.publish` is a trusted-host admission boundary, not a consent/token provenance authenticator. Future live setup requires eligible app, separate resource-level consent, current exact returned scopes and account/site/target identity with actual finite expiry. The local maximum remaining lease is one hour, not a provider lifetime assumption. No token/secret should be pasted in config, chat or browser forms as a workaround. No live revocation claim.

## Reproducible verification

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_confluence_provider.py -v
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_confluence_workflow.py -v
.venv\Scripts\python.exe -m unittest discover -s ops -p test_confluence_owner_profile.py -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_connection_directory.py -v
.venv\Scripts\python.exe ops/test_voice_studio_confluence.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/confluence-metadata-browser-proof-new
```

3 actual provider tests including 22 negative provider response variants, 5 invalid local grant/target/expiry dispatch variants, 7 invalid publications, exact five GETs and payload-free local revoked tombstone. 5 integrated owner-review workflow, 1 profile and 3 registry tests passed. 5 directory tests passed. Actual authenticated disposable Chromium .vance/confluence-metadata-browser-proof-20261130/report.json passed all five stages: requirements guide, exact masked chooser and no network before explicit review, exactly five fixed GETs including site and current user before/after the selected page, literal one-use current page metadata on desktop/mobile, no model/SQL imported metadata/browser storage, transient/session close and strict owned Chromium cleanup. No live provider calls or spend.
