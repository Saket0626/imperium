# Calendly - independently admitted own standard solo event type

## Requirements and evidence (November 30, 2026)

Official sources:

- [Authorization scopes](https://developer.calendly.com/docs/authentication/scopes) documents `users:read` for GET `/users/me` and `event_types:read` for GET `/event_types/{uuid}`. The event-type scope also permits other reads, including available-time and membership endpoints. VANCE restricts its request to one reviewed event type. Legacy `default` grants can retain broad access; they are rejected, as are extra scopes and write scopes.
- [OAuth 2.1 app setup](https://developer.calendly.com/docs/authentication/creating-an-oauth-app) documents registered app, exact callback, auth code + PKCE, confidential client credentials and explicit scopes. A Sandbox app can use localhost for testing; Production requires HTTPS. [Get access token](https://developer.calendly.com/api-docs/calendly-o-auth/o-auth/post-oauth-refresh-token) specifies a two-hour access token. No live registration, auth flow or refresh performed.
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

## Explicit setup gate

Studio exposes a requirements guide, not a live OAuth wizard. Future trusted-host configuration:

```json
{
  "calendly": {
    "enabled": true,
    "expected_subject": "<verified opaque user ID>",
    "expected_organization_id": "<verified opaque organization ID>",
    "client_id": "<verified registered client ID>",
    "account_context": "scoped-oauth",
    "metadata_retention": "transient-only",
    "encryption_key_env": "VANCE_CALENDLY_ENCRYPTION_KEY",
    "operations": ["calendly.event_type.get"]
  }
}
```

The protected launcher retains nonsecret identity pins and uses independent protected encryption key material, rejecting equivalent peer keys. `CalendlyConnectionStore.publish` is trusted-host metadata publication, not a consent authenticator. App secret/access token are stored only within the independent encrypted grant, never in raw config or chat. Scope, account and exact event ownership are rechecked at read. No auto-renew or refresh token. The next live step would require an existing eligible app, explicit approved authenticated OAuth with exact scopes and verified account/type pins; no provider setup action is performed here.

## Reproducible verification

```powershell
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_calendly_workflow.py -v
.venv\Scripts\python.exe -m unittest discover -s ops -p test_calendly_owner_profile.py -v
.venv\Scripts\python.exe ops/test_read_provider_registry_contract.py
.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_connection_directory.py -v
.venv\Scripts\python.exe ops/test_voice_studio_calendly.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/calendly-metadata-browser-proof-new
```

4 workflow tests, 23 negative provider-response variants plus local invalid scope/expiry/admission and forged-digest/revocation isolation; 1 owner profile, 3 registry and 5 directory tests passed. Actual disposable authenticated Chromium `.vance/calendly-metadata-browser-proof-20261130/report.json` passed all five stages: requirements guide, masked exact target chooser, explicit review, five requests (two body-only identity introspection POSTs, two current-user GETs, one exact event-type GET), literal desktop/mobile one-use temporary display, zero model/SQL provider metadata/browser storage, close and strict owner-process cleanup. No spend, real provider access or live account claim.
