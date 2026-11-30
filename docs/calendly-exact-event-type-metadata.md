# Calendly - independently admitted own standard solo event type

## Requirements and evidence (November 30, 2026)

Official sources:

- [Authorization scopes](https://developer.calendly.com/docs/authentication/scopes) documents `users:read` for GET `/users/me` and `event_types:read` for GET `/event_types/{uuid}`. The event-type scope also permits other reads, including available-time and membership endpoints. VANCE restricts its request to one reviewed event type. Legacy `default` grants can retain broad access; they are rejected, as are extra scopes and write scopes.
- [OAuth 2.1 app setup](https://developer.calendly.com/docs/authentication/creating-an-oauth-app) documents registered app, exact callback, auth code + PKCE, confidential client credentials and explicit scopes. A Sandbox app can use localhost for testing; Production requires HTTPS. [Get access token](https://developer.calendly.com/api-docs/calendly-o-auth/o-auth/post-oauth-refresh-token) specifies a two-hour access token. Local Sandbox auth flow implemented against disposable fixtures; no actual registration, live provider consent or refresh performed.
- [Introspect token](https://developer.calendly.com/api-docs/calendly-o-auth/o-auth/post-oauth-introspect) documents form-encoded POST `/oauth/introspect` with client ID, secret and token in the body; response has active flag, exact scope string, client ID, owner and organization URIs, expiry and issued-at time. All of those optional return values are mandatory for this narrow adapter. The endpoint can introspect refresh tokens too; independently trusted admission must establish an access token, and subsequent `/users/me` proves Bearer API access. No refresh token is accepted or stored.
- [Current user](https://developer.calendly.com/api-docs/calendly-api/users/get-current-user) confirms exact user URI, current organization URI and `resource_type=User`. [Event type](https://developer.calendly.com/api-docs/calendly-api/event-types/get-event-type) documents exact UUID lookup, provider-returned canonical URI and profile owner. Provider IDs are opaque strings, including compact alphanumeric IDs in examples, not necessarily RFC4122 UUIDs. The returned configuration includes descriptions, links, custom questions, notes, locations and other fields; these are immediately discarded, never traversed or displayed.
- [API FAQ](https://developer.calendly.com/docs/getting-started/frequently-asked-questions) states the API is generally available including Free, apart from specified Enterprise-only endpoints. [API rate limits](https://developer.calendly.com/api-docs/overview/rate-limits) document 50 requests/user/minute Free, 500 paid, and a token issuance limit of 8/user/minute. Actual owner/app/access eligibility is unverified and no purchase or subscription change permitted. Five bounded calls per reviewed read, no automatic retry, no available-time/list polling.

**Evidence: local fixture verified only, not a connected Calendly account.** Existing eligible registered scoped OAuth app, approved consent, token provenance, user/organization/registered client pins, exact own event type admission and applicable policy/data handling remain prerequisites. No real signup, credentials, provider traffic, actual owner data, billing or upgrade.

## Read contract

- Namespace `calendly-read`, operation `calendly.event_type.get`. Independently admitted precise user, organization, registered client, up to 20 exact opaque event type IDs, exact scopes and finite access-token lease. No PAT, legacy default scopes, group/team event, scheduling, invitee data, locations, links, availability, inventory, search or write.
- Explicit current normal owner review of one admitted ID. Fixed request sequence: POST `https://auth.calendly.com/oauth/introspect` (client ID/secret/access token in form body only), GET `https://api.calendly.com/users/me`, GET `https://api.calendly.com/event_types/{id}`, repeat current user and introspection. All API GETs use Bearer header; no arbitrary URL, redirect, cookie, proxy, query/traversal or write. Introspection POST is informational, not a scheduling mutation.
- Both introspections must report active exact client, current user and organization URIs, exact read scope pair and plausible unexpired issued/expiry times within two hours. Both user reads must match exact User resource/current organization. Event URI must exactly match the admitted ID; `profile.type=User` and `profile.owner` exact owner URI; require nondeleted standard solo type. Group/team/adhoc or owner/URI mismatch refuses verification. Local grant and review checked before/during/after every bounded response. No claim of bookable slots or actual booking.
- Render only literal temporary event name (bounded to 240 chars, obvious link/credential/email/phone markers withheld, not comprehensive PII detection), reported default duration, active flag, and solo meeting type. Other provider response fields including descriptions, locations, scheduling URL, internal notes, user name/email and custom questions never enter the transient projection, ordinary chat, model, browser storage, durable results or memory. Raw response necessarily arrives in-process but is immediately projected/discarded. No links followed. No inferred recipient authority.
- Generic durable audit receipt records verified provider/operation/retrieval and `provider_metadata_persisted=false`. Owner-authored exact target pin remains for review and is masked from reasoning. Local removal fences pending reads, clears presentation and independent encrypted grant without affecting peers; not provider-side revocation. [Provider revoke endpoint](https://developer.calendly.com/api-docs/calendly-o-auth/o-auth/post-oauth-revoke) and provider uninstall remain separately gated and unverified.

## Guided owner-local Sandbox setup

Studio exposes a private terminal setup guide. Production live OAuth is still gated. A registered, eligible existing Sandbox app must have both exact read scopes and its registered callback set to the identical localhost URI; do not register, purchase or upgrade anything automatically. Use the following ignored owner profile:

```json
{
  "calendly": {
    "enabled": true,
    "expected_subject": "<verified opaque user ID>",
    "expected_organization_id": "<verified opaque organization ID>",
    "client_id": "<verified registered client ID>",
    "account_context": "scoped-oauth",
    "oauth_environment": "sandbox",
    "oauth_local_test": true,
    "callback_port": 8797,
    "registered_redirect_uri": "http://localhost:8797/vance-calendly",
    "oauth_client_secret_env": "VANCE_CALENDLY_CLIENT_SECRET",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_CALENDLY_ENCRYPTION_KEY",
    "operations": ["calendly.event_type.get"]
  }
}
```

The normal protected Studio launcher retains only the required nonsecret runtime identity pins and the separate Fernet key reference; it does not load the OAuth app secret. Setup independently obtains the registered app secret using the existing Windows CurrentUser DPAPI protected file, outside checkout/state; no parent-process app-secret environment fallback. Use the existing secure local helper (never plaintext on a command line or in chat) for an already obtained client secret and existing independent protected encryption key. This setup does not generate/rotate either value. The child is isolated from unrelated environment variables, validates exact registered callback and profile, then removes both protected environment references before launching the browser.

Plan only, without reading any protected values, starting a browser or calling a provider:

    .\ops\vance-calendly-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <registered-client-id> -CallbackPort 8797 -ExactEventTypes -PlanOnly

After the real app prerequisites and owner consent genuinely exist, close Studio, open a private interactive terminal, rerun without -PlanOnly and use only known exact event type IDs. -ReplaceExisting is required for an existing/tombstoned revision, never implicit. The finite setup: pick 1-3 known IDs; type READ ONLY to open the separate sandbox sign-in; exact localhost path/Host and single-use S256/state callback; documented confidential Basic token exchange with code verifier; verify exact token owner/org/scopes, introspection and current user; digest-bound account confirmation; then distinct digest-bound target confirmation. Only then request one exact own standard solo event-type proof per admitted target, bracketed by current introspection and user checks. All proof metadata is discarded. CAS publishes only verified exact pins and encrypted client secret/access token; verify new revision/epoch before reporting saved authorization. Refresh token discarded. Bad, cancelled, stale, expired, revoked or changed review leaves no newly verified grant. No automatic reuse of an existing grant.

Current setup is Sandbox localhost only, not a production hosted callback. No credentials are asked for in a browser body or regular chat. Local Studio Remove connection independently fences pending access and erases the saved grant payload (retains a tombstone), without contacting Calendly or removing the separately configured DPAPI app registration secret. Provider-side token revocation or app uninstall is distinct; only use actual owner/provider evidence. Do not infer remotely revoked from local removal. No automatic deletion of app registration/credentials.

## Reproducible verification

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_calendly_workflow.py -v
.venv\Scripts\python.exe -m unittest discover -s ops -p test_calendly_owner_profile.py -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_connection_directory.py -v
.venv\Scripts\python.exe ops/test_voice_studio_calendly.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/calendly-metadata-browser-proof-new
```

4 workflow tests, 23 negative provider-response variants plus local invalid scope/expiry/admission and forged-digest/revocation isolation; 1 owner profile, 3 registry and 5 directory tests passed. Actual disposable authenticated Chromium `.vance/calendly-metadata-browser-proof-20261130/report.json` passed all five stages: requirements guide, masked exact target chooser, explicit review, five requests (two body-only identity introspection POSTs, two current-user GETs, one exact event-type GET), literal desktop/mobile one-use temporary display, zero model/SQL provider metadata/browser storage, close and strict owner-process cleanup. No spend, real provider access or live account claim.


Guided setup verification:

    .venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_calendly_setup.py -v
    .venv\Scripts\python.exe -m unittest discover -s ops -p test_vance_calendly_setup_launcher.py -v
    .venv\Scripts\python.exe ops/test_voice_studio_calendly_setup.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/calendly-setup-browser-proof-new

8 setup tests passed (7 actual loopback setup contract tests and 1 private CLI cancellation/no protected-environment forwarding guard), including wrong state/Host/path, duplicate state, denied callback, exact confidential exchange/verifier, wrong/expired scopes/identity/event, forged/changed/revoked reviews, protected CAS and encrypted local removal with payload-free revoked tombstone. 5 copied Windows DPAPI launcher tests passed (PlanOnly no credentials/network/child, synthetic key plus app secret only, wrong callback/config/peer material and environment app-secret refusal). Actual Chromium synthetic consent and localhost callback proof .vance/calendly-setup-browser-proof-20261130/report.json passed: one token POST, three authenticated introspections, four exact API GETs, both reviews, encrypted grant publication and independent local revoke, owned browser closed. Existing normal read with updated setup guide rechecked in .vance/calendly-setup-guide-browser-proof-20261130/report.json (all five stages, one-use metadata, owned Chromium closed). All proof exclusively synthetic; $0 and live provider calls zero.
