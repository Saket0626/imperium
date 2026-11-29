# Google Chat exact named-space metadata — isolated read contract

Official Google documentation reviewed 2026-11-29:

- [Get a space](https://developers.google.com/workspace/chat/api/reference/rest/v1/spaces/get) and [space resource](https://developers.google.com/workspace/chat/api/reference/rest/v1/spaces): fixed v1 GET accepts delegated user `https://www.googleapis.com/auth/chat.spaces.readonly`; exact resource name `spaces/{space}`, positive `spaceType=SPACE`, display name (128 characters), optional creation timestamp.
- [Official generated REST discovery](https://github.com/googleapis/google-api-go-client/blob/main/chat/v1/chat-api.json) documents the global partial response `fields` query parameter; no metadata fallback if the selector is unavailable. [Chat API overview](https://developers.google.com/workspace/chat/api/reference) explains default fields may be absent. Missing creation is unknown, not a fabricated date.
- [Authentication scopes](https://developers.google.com/workspace/chat/authenticate-authorize) document a broader read-only space authorization, including listing spaces and pinned messages. VANCE uses neither capability, does not call message endpoints, and does not request message, membership, admin, app-bot or write scopes.
- The [Chat API configuration prerequisites](https://developers.google.com/workspace/chat/configure-chat-api) require an eligible business or enterprise Google Workspace account with Chat access and appropriate project/app configuration. [Google Workspace Standard Tier](https://developers.google.com/workspace/guides/quota-usage-tiers) documents no-cost API enablement within published quotas and no billing card requirement. This does not prove the owner has an eligible existing account, nor authorize upgrades, app registration or additional quota. [Workspace user data policy](https://developers.google.com/workspace/workspace-api-user-data-developer-policy) applies; the proposed minimal user-visible integration is transient-only and requires policy/consent verification before live enablement.

## Contract

`chat.space.get` provider `google-chat`, namespace `google-chat-read`, exact independent scopes `openid`, `https://www.googleapis.com/auth/userinfo.email` and `https://www.googleapis.com/auth/chat.spaces.readonly`. Up to twenty owner-entered exact named-space IDs, case-sensitive, local closed ID alphabet and no raw URLs, aliases or path traversal. Example command:

```
Read Google Chat space metadata for space ID "<exact space ID>"
```

The request reconstructs fixed `GET https://chat.googleapis.com/v1/spaces/<ID>?fields=name,spaceType,displayName,createTime`. No admin access flag, enumeration, group chat or direct message reads, pins, messages, members, descriptions, guidelines, sharing, history settings, links, writes or recipient authority. Positive exact response name and named-space kind required; any extra or missing required field refuses. Read access is not evidence of the user's membership, ownership or control. Two exact metadata reads bracketed by Google OIDC UserInfo subject and verified email checks, with valid positive managed hosted-domain evidence consistent before and after; mismatched identity, changed metadata, epoch/revision, cancellation, expired access, throttle/redirect, malformed or large response fail closed. Four fixed GETs, no refresh/retry, bounded 64 KiB each and 30-second total operation. All provider text inert.

The detached owner-only transient projection contains only bounded literal display name, named space kind, optional UTC creation timestamp and explicit negative membership/ownership/recipient/import markers. Generic durable audit only provider/operation/verified/retrieved_at/provider_metadata_persisted=false. No raw metadata, provider response hashes, identity or target IDs from returned data in durable result, conversation, model, carrier or memory. Exact separately owner-selected IDs may be stored as encrypted grant pins; existing independently scoped Google grants are unaffected by revocation.

## Fixture evidence and remaining gate

Thirteen disposable local HTTP and encrypted grant tests. Integrated exact host/runtime/Studio contract now passed actual owner-authenticated disposable Chromium. Final report .vance/studio-google-chat-transient-20261130-diagnostic/report.json: seven stages, three exact reviewed reads, twelve fixed fixture GETs (six identity, six metadata), literal one-use transient output, unknown creation, generic audit, private/rejoin/revoke/peer/offline, 390px mobile and strict owned browser8→0. Zero model, provider-returned raw SQL, new real provider or spend. Earlier initial badge mismatch was repaired; second temporary-result timeout remained unexplained, final longer bounded diagnostic harness passed without further production change. 51 combined host/provider/setup/registry-related tests;3 cross-layer registry and6 V8. This is implemented fixture support, not a live connected account. Actual existing eligible account, separately configured and policy-approved Desktop OAuth client, exact consent and transient host gate remain prerequisites. No owner account, credentials, access, provider call, registration, consent, paid plan or spend occurred.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.vance/activity-env/Scripts/python.exe -m unittest test_pilot_google_chat_provider test_pilot_google_chat_connection
```
