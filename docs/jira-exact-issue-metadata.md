# Jira Cloud - independently admitted exact issue metadata

## Requirements and evidence (November 30, 2026)

Official sources:

- [Jira Cloud OAuth 2.0 (3LO)](https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/) documents the authorization code flow with registered OAuth app, consent, client credentials, registered redirect and state. The current documentation distinguishes account-level from resource-level site-restricted grants. The latter permit only explicitly selected sites. `GET https://api.atlassian.com/oauth/token/accessible-resources` identifies current token resources and resource scopes; it does not establish actual project/issue permissions, and duplicate resource IDs can occur across products. Use the documented fixed `api.atlassian.com/ex/jira/{cloudid}/...` gateway, not a provider-returned URL. The integration requires trusted independent site-restricted consent provenance; a singleton resource response is not proof of grant type. No live onboarding is asserted.
- [Jira permission scopes](https://developer.atlassian.com/cloud/jira/platform/scopes-for-oauth-2-3LO-and-forge-apps/) recommends classic scopes. The narrowest straightforward classic pair for the current user and exact issue is `read:jira-user` and `read:jira-work`; these are broader than this connector's projection and include other read operations. VANCE requires exactly this pair and independently limits every destination, target, fields and review. No write, management or offline scope.
- [Current Jira user](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-myself/#api-rest-api-3-myself-get) documents the authenticated site `/rest/api/3/myself` endpoint and `read:jira-user`. Check exact current `accountId`, active status and Atlassian account type. Discard returned profile, identity disclosures and avatar URLs.
- [Get issue](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/#api-rest-api-3-issue-issueidorkey-get) documents the exact issue endpoint, browser/project and issue-level security permissions, `read:jira-work` and selectable fields. It can fall back to case-insensitive moved-key lookup; this adapter uses only exact admitted immutable numeric-string issue ID and requires exact returned ID, never key aliases or search. Jira's current access rules may still deny the read.
- [Jira Cloud rate limits](https://developer.atlassian.com/cloud/jira/platform/rate-limiting/) include hourly points-based app quotas (default shared global pool 65,000 points/hour, per-tenant quotas subject to review) and per-endpoint/tenant burst limits. No actual owner entitlement or production-scale quota is inferred. Five bounded GETs per independently reviewed read, no quota purchases, retry loops or assumed owner entitlement. A rate-limit response fails closed without claiming completion.

Fixture-verified only; not connected to an actual Jira account. No provider access, OAuth registration, live consent, acquisition of credentials, paid service, upgrade, actual customer data or production availability. Actual eligible Jira Cloud account, app permissions, distribution review as applicable, account/site identity and consent provenance remain prerequisites.

## Reviewed metadata contract

- `jira-read` independent namespace, `jira.issue.get` operation. Trusted grant pins exact active Atlassian account ID, Cloud ID UUID, canonical `https://<site>.atlassian.net` URL and explicit site-restricted authorization provenance, up to 20 exact numeric issue IDs, exact scopes and finite local access-token lease. No on-demand scope expansion, arbitrary site, numeric-to-number coercion, issue key/search or offline operation.
- Explicit current normal owner review of one admitted numeric issue ID. Read sequence: `GET /oauth/token/accessible-resources` exactly one matching resource and exact read pair; `GET /ex/jira/{cloudid}/rest/api/3/myself` exact current active Atlassian account; `GET /ex/jira/{cloudid}/rest/api/3/issue/{issueId}?fields=summary,status,issuetype,created,updated&fieldsByKeys=false`; repeat identity then resource checks. Fixed origin only, Bearer token in header, no redirects, cookies, proxies, response-driven URL, uncontrolled retries or writes. Local grant/approval/deadline checked during each bounded response. No additional sites, duplicate resources, wrong account or site, scope drift, expired/revoked local grant, wrong issue or unexpected fields can verify.
- Present only issue summary, provider-reported status and issue type names, and creation/modification timestamps normalized to UTC (including Jira offsets such as `-0600`). This is not an independently verified work completion or ownership/recipient claim. Selected status/type metadata may include nested description/icon URL fields; discard them, do not request descriptions/comments or other issue fields, and never follow returned URLs. Literal bounded previews with obvious credential/link/email/phone markers withheld, not comprehensive PII detection. No imported data in ordinary thread, model, durable action result, browser storage or memory.
- Generic durable audit receipt records verified operation/provider/retrieval time and `provider_metadata_persisted=false`. Owner-authored exact target pin remains for review and is masked from reasoning. Local removal fences pending reads, clears transient presentation and encrypted grant independently of peer connectors. Provider-side app uninstall/revocation is a different operation and remains unverified.

## Explicit setup gate

Studio provides a requirements guide; no live OAuth wizard or token form. A future trusted operator can configure:

```json
{
  "jira": {
    "enabled": true,
    "expected_subject": "<verified Atlassian account ID>",
    "expected_cloud_id": "<verified cloud UUID>",
    "expected_site_url": "https://<verified-site>.atlassian.net",
    "account_context": "site-restricted",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_JIRA_ENCRYPTION_KEY",
    "operations": ["jira.issue.get"]
  }
}
```

The launcher retains these nonsecret identity pins, recognizes an independent protected key, and rejects peer-equivalent key material. `JiraConnectionStore.publish` accepts reviewed trusted-host grant context, identity and target pins, scope pair, finite access-token expiry and encrypted credential. It is not a consent authenticator. The connector requires a remaining local lease of no more than one hour, regardless of provider maximum; actual granted expiry must be captured through future admission. No refresh token or automatic renewal. Real app approval, resource-level consent proof and provider revocation remain external prerequisites.

## Verification

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_jira_workflow.py -v
.venv\Scripts\python.exe -m unittest discover -s ops -p test_jira_owner_profile.py -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_connection_directory.py -v
.venv\Scripts\python.exe ops/test_voice_studio_jira.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/jira-metadata-browser-proof-new
```

4 workflow tests (15 provider negative-response variants plus local wrong scope/target/expiry/grant-context, forged digest, revocation isolation), 1 owner profile, 3 registry, 5 directory tests passed. Actual disposable Chromium `.vance/jira-metadata-browser-proof-20261130/report.json` passed all five stages: requirements guide, exact masked target chooser, no HTTP before review, exactly two current-site and two current-user GETs bracketing one exact issue GET, verified temporary literal desktop/mobile panel, no model/SQL/provider metadata/browser storage, transient display and session closure, strict owner-process cleanup. $0, no live provider, no consent or true connected-account claim.
