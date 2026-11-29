# Microsoft Teams exact channel metadata — isolated read contract

Official Microsoft Graph v1.0 documentation checked 2026-11-29:

- [Get channel](https://learn.microsoft.com/graph/api/channel-get?view=graph-rest-1.0): work/school delegated `Channel.ReadBasic.All` is the least privileged permission for this channel GET; personal Microsoft accounts are not supported. Documented `$select` allows a fixed projection. The grant scope is broader than the VANCE operation; the owner admits exact team/channel pairs locally.
- [Channel resource](https://learn.microsoft.com/graph/api/resources/channel?view=graph-rest-1.0): exact channel ID, tenant ID, display name, membership type, archive state and creation timestamp. Membership type describes a channel, not this user's membership.
- [Get user](https://learn.microsoft.com/graph/api/user-get?view=graph-rest-1.0), [List organizations](https://learn.microsoft.com/graph/api/organization-list?view=graph-rest-1.0) and [permissions reference](https://learn.microsoft.com/graph/permissions-reference): delegated `User.Read` permits self identity and limited organization identity fields. Require exact `/me?$select=id` and `/organization?$select=id` proof; actual tenant/app eligibility and its directory access policy remain a live setup prerequisite.
- [Microsoft Graph metered APIs overview](https://learn.microsoft.com/graph/metered-api-overview): this contract is not a claim of free Teams licensing or universal app registration/tenant consent. An existing eligible work/school Teams account and independently consented delegated app must be confirmed before any live use. No purchase, upgrade or registration occurred.

## Closed operation

`microsoft-teams.channel.get`, provider `microsoft-teams`, independent namespace `microsoft-teams-read`, exact scopes `User.Read + Channel.ReadBasic.All`, metadata retention `transient-only`. Owner explicitly selects up to twenty exact pair bindings: team UUID plus case-sensitive standard channel ID matching the supported `19:...@thread.tacv2` form. Example syntax (synthetic placeholders only):

```text
Read Microsoft Teams channel metadata for team ID "<team-guid>" channel ID "<channel-id>"
```

No inventory, channel discovery, cross-tenant or private/shared channel access, messages, members, links, email, descriptions, files, contacts, imports, joins, writes or recipient authority. The selected channel response must match the exact channel ID and same expected tenant; missing tenant evidence, nonstandard/unknown channel type, extra fields, expired grant, changed/revoked scope or mismatched identity fail closed. Successful delegated exact GET proves access, not user membership, team ownership or authority to message. No broader Team.ReadBasic.All, directory roster, message or application permissions are requested.

Five fixed GETs at most: exact self and organization identity before the one channel request, and the same self/organization check after. Channel field mask only `id,displayName,membershipType,isArchived,createdDateTime,tenantId`; bounded 64 KiB response and 30-second total budget, no arbitrary path/URL, redirection, refresh, retries, provider continuation or unselected fields. Wrong/null required identity or malformed/extra fields cannot yield success. Missing optional archive/creation metadata remains unknown rather than invented.

Display only verified transient literal display name, channel kind, archive state and creation time. Current owner scope gates its delivery; no model raw metadata, durable result rows, target IDs, response digest or count in generic successful audit. The encrypted grant stores separately owner-selected pair pins, exact delegated scopes, subject and tenant, finite token/expiry, revision and provider admission epoch. Generic durable success audit is only provider/operation/verified/retrieved_at/provider_metadata_persisted=false. A revocation of this namespace cannot revive or change Microsoft To Do or other grants.

## Evidence and remaining dependency

Synthetic disposable Graph HTTP fixtures and encrypted local grant files only. Ten targeted tests cover exact five GETs and field mask, missing optional fields, wrong tenant/subject/pair/case, personal account, forged receipts, invalid scopes, redirects/throttles/oversize/extra data, late revocation and revision swap, key/protected storage, expiration and peer isolation.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.vance/activity-env/Scripts/python.exe -m unittest test_pilot_microsoft_teams_provider test_pilot_microsoft_teams_connection
```

Shared registry, exact plan, owner local key launcher and Studio integration now pass actual authenticated Chromium with synthetic disposable HTTP. Seven stages in .vance/studio-teams-transient-20261129/report.json: independent guide, masked exact-pair chooser, standard review, one-use literal transient output, unknown archive/creation fields, private and normal rejoin, revoke/rejoined peer grant, Offline no read/view, 390px mobile, strict owned Chrome 8→0/exit0. Three reviewed reads caused fifteen exact GETs (12 identity,3 channel); no model, raw returned metadata in SQL, replay or real provider call. Final14 provider+workflow checks passed;8 OAuth fixtures,7 Windows DPAPI setup checks,36 owner key launcher tests and6 V8 Teams checks. No real Teams account, token, app, consent, API endpoint or charge was used. This is a callable fixture-verified Studio connector and protected owner-local setup command, not a live connected account. Before integrating any live setup, verify existing eligible account/tenant/app consent and exact identity proof under these scopes and the transient host contract; use separate protected key/app client and explicit exact reviewed team/channel pins without inventory. No broader scope or access request is allowed as a fallback.
