# HubSpot - independently admitted exact CRM company metadata

## Evidence and requirements (November 29, 2026)

Official references:

- [Current OAuth token guide](https://developers.hubspot.com/docs/api-reference/latest/authentication/manage-oauth-tokens): OAuth access tokens expire in 30 minutes. The 2026-09 introspection endpoint identifies the installation user, Hub ID, application and client by form-encoded POST and reports token status, expiry and scopes. The example response also echoes the credential and contains a user email, domain and signed token fields; these are discarded. An installation token represents the app's access to its installed account, not independent proof that the user presently owns a given record. No client-credentials, static private app token, refresh token or broad scope is accepted by this adapter.
- [Company API](https://developers.hubspot.com/docs/api-reference/latest/crm/objects/companies/get-company) documents GET `/crm/objects/2026-09/companies/{companyId}`, the `crm.objects.companies.read` scope, optional exact property selection and archived filter, and response ID/timestamps. The default OAuth scope and company read scope are the only accepted pair. No association or property-history parameters are sent.
- [Developer scope requirements](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/authentication/scopes) distinguish required, conditional and optional scopes and account-tier eligibility. No extra scopes are granted or requested. App installation permissions, registered confidential OAuth client, exact account/user/app/client pins, actual company admission and explicit consent remain prerequisites.
- [API usage guidelines](https://developers.hubspot.com/docs/developer-tooling/platform/usage-guidelines) describe marketplace-distributed OAuth quotas (110 per 10 seconds per installing account), privately distributed app quotas depending on subscription, and Free/Starter private app quotas. These are policy documentation, not a claim that this owner's actual account or planned app is eligible at $0. Three bounded calls per reviewed read, no automated retry or quota purchases. HTTP 429 yields sanitized uncertainty rather than success.
- [OAuth v1 sunset](https://developers.hubspot.com/changelog/v1-oauth-api-deprecation) is scheduled for February 16, 2027. No token or secret enters legacy URL paths/query strings. [App listing/certification changes](https://developers.hubspot.com/changelog/app-listing-and-app-certification-requirement-updates-for-may-2026) describe current production distribution/revocation requirements, including provider-side app uninstall. This fixture is not a marketplace or production distribution claim.

**Evidence: real local HTTP fixture and authenticated disposable Chrome, not a live HubSpot account.** No registration, actual account consent, provider request, credential acquisition, billing, subscription or imported data occurred. The owner-local OAuth admission flow is not yet implemented; app-specific entitlement, consent, exact pins, provider terms/data handling and live read/revocation remain external prerequisites. No actual credentials should be pasted in chat, a browser form or config.

## Reviewed read and privacy boundary

- Namespace `hubspot-read`, operation `hubspot.company.get`. One exact numeric CRM company ID (opaque string), independent pre-admitted target set, and explicit current owner review. No account inventory, lookup by name/domain, CRM search, contacts, notes, deals, associations, email, phone, traversal, write, offline work or recipient authority.
- Fixed sequence: `POST https://api.hubspot.com/oauth/2026-09/token/introspect` (client ID, confidential client secret, `token_type_hint=access_token`, token in form body only), `GET https://api.hubapi.com/crm/objects/2026-09/companies/{id}?properties=name,industry&archived=false` (Bearer token in header only), identical introspection again. Both identities must have exact active access token, subject, portal/HUB, app, client, scope set and a positive reported remaining lifetime. The local grant is rechecked before, during and after each bounded response; no redirects, arbitrary URL, proxies, cookies or automatic retry. Introspection POST is informational, not a CRM mutation.
- Company response must be the exact admitted ID, unarchived, with selected properties only; known default identity/timestamp fields are discarded. Reject nonempty associations/history, unapproved properties or malformed identities/dates. The optional response URL is never followed, displayed or retained. Name/industry are bounded literal untrusted text previews; values with obvious link, credential, email or phone-like markers are withheld; this is not comprehensive PII detection. Names are not identities or proof of ownership. Missing properties remain unavailable, not guessed.
- Only the name, industry and UTC creation/modification timestamps are presented in the one-use transient Studio panel. No imported data in normal chat, model, logs, local/session browser storage, durable results or memory. Owner-authored exact target pin is retained for review and masked from reasoning. Durable verified receipt contains operation/provider/retrieval time and `provider_metadata_persisted=false`, not the imported data. No auto-import or recipient authority.
- Removing the connection invalidates and fences pending reads, clears protected local grant and presentation, independently of peer connectors. Local removal is not verified provider revocation. Provider-side uninstall/revocation remains a separate gated live operation.

## Exact local profile (not a live OAuth wizard)

Studio shows a requirements guide. A future trusted operator can set:

```json
{
  "hubspot": {
    "enabled": true,
    "expected_subject": "<verified numeric user ID string>",
    "expected_portal_id": "<verified numeric HUB ID string>",
    "expected_app_id": "<verified numeric app ID string>",
    "client_id": "<verified public client UUID>",
    "account_context": "oauth-installation",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_HUBSPOT_ENCRYPTION_KEY",
    "operations": ["hubspot.company.get"]
  }
}
```

The parent launcher retains these nonsecret fields only and loads independently protected Fernet key material, rejecting equivalent peer keys. `HubSpotConnectionStore.publish` is a trusted host boundary, not a consent flow or credential authenticator: it accepts exact identity pins, selected company ID strings, exactly the two scopes and a finite access-token expiry; dispatch additionally requires a remaining lease of at most 30 minutes. The app's protected client secret and access token reside only inside that encrypted grant, never raw config. No refresh token or automatic renewal. Real OAuth setup must independently establish app and consent provenance before publishing any grant. An expired grant fails closed.

## Reproducible verification

From repository root, with existing virtual environment:

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_hubspot_workflow.py -v
.venv\Scripts\python.exe -m unittest discover -s ops -p test_hubspot_owner_profile.py -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_connection_directory.py -v
.venv\Scripts\python.exe ops/test_voice_studio_hubspot.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/hubspot-metadata-browser-proof-new
```

Verified locally: 4 workflow cases (16 provider negative-response variants in addition to independent local scope/expiry/admission and forged-digest checks), 1 owner-profile case, 3 registry cases, 5 directory cases. Actual browser report `.vance/hubspot-metadata-browser-proof-20261129/report.json`: requirements guide; masked exact chooser; no network before digest-bound review; two identity POST requests (body-only synthetic secrets) and one exact company GET; literal desktop/mobile temporary preview; no model, durable imported provider data or browser storage; close and ownership-marker-confirmed process cleanup. Zero real provider calls and $0 expenditure. Targeted fixture tests independently prove wrong/false/expired grants, account/app/client mismatch, unexpected metadata, local removal and peer-grant isolation. No production readiness or live-account claim.
