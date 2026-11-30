# Wrike — exact owner-assigned base work schedule (fixture only)

**A local fixture capability, not a live connection.** Wrike Work Schedules are not available on Free; current Team, Business, Pinnacle and Apex and eligible legacy Business/Enterprise plans support the feature. Per-day capacity features can have additional entitlement limits. Use only an existing eligible account and its established app authorization. No registration, trial, upgrade, consent, payment, public callback or live provider call has been performed. The explicit local profile `existing_work_schedule_entitlement: true` is a setup prerequisite, not provider proof of subscription. If scopes, account or schedule access cannot be proved at runtime, refuse the read.

## Current documented contract (2026-11-30)

- [OAuth 2.0 authorization](https://developers.wrike.com/docs/oauth-20-authorization) describes authorization-code client authentication, scopes, expiring access tokens and the returned API host. [Read-only scope](https://developers.wrike.com/changelog/monday-march-02-2015) identifies `wsReadOnly`.
- [Get Contacts](https://developers.wrike.com/reference/getcontactsempty) documents `me=true`, optional `workScheduleId` and `wsReadOnly`. [Get Work Schedule](https://developers.wrike.com/reference/getworkschedulessingle) documents exact resource ID and `amReadOnlyWorkSchedule` (without optional user IDs).
- [Wrike API access](https://help.wrike.com/hc/en-us/articles/210409445-Wrike-API), [Work Schedules plan eligibility](https://help.wrike.com/hc/en-us/articles/360006843194-Work-Schedules-in-Wrike) and [Managing Daily Capacity](https://help.wrike.com/hc/en-us/articles/4699841221527-Managing-Daily-Capacity-in-Work-Schedules) distinguish API access from feature eligibility and explain base capacity.
- Exact independently obtained grant scopes: `wsReadOnly` + `amReadOnlyWorkSchedule` only. Provenance must come from trusted owner-local OAuth exchange, not copied existing tokens, token claims, model inference or config assertion. No live scope/app introspection claim. The scope itself is broader than the actual endpoint selection; the implementation never enumerates users/tasks.
- Protect a separate one-hour-or-shorter access token under its independent encrypted local connection namespace `wrike-read`. Pin app client, allowed OAuth-returned host (`www.wrike.com`, `app-eu.wrike.com`, `app-us2.wrike.com`), exact authenticated subject, account and exact schedule ID. No refresh or automatic renewal. Reject multi-account/nonowner/nonactive/external profiles.
- Exact command: `Read Wrike base work schedule ID "IEAGIITRABCD1234"` (synthetic example). Authenticated Studio review required. Only four HTTPS GETs: self (`/api/v4/contacts?me=true&fields=["workScheduleId"]`), exact assigned schedule twice (`/api/v4/workschedules/{id}`, no other fields), then self again. Fixed host, redirect refusal, bounded response/time, grant and approval recheck before/after each read and while receiving data. The current-self API includes raw baseline identity/profile data (including email, names and possible phone/location) which is discarded, never selected for display or retained. No optional user IDs or other schedule fields.
- Two base schedule projections must agree; both current-self checks must prove active account owner and exact assignment. Exact provider title, base type and ordered declared weekdays only; explicitly reported capacity minutes whole and bounded to 24h/day, missing capacity stays unknown. Do not infer work hours, shifts, weekends, actual availability, exceptions, leave, holidays, other users, calendar conflicts or free slots. No writes, discovery, attachments, URLs, prompt ingestion or automatic import.
- Host delivers the closed projection transiently inside the authenticated browser only. Literal title cannot become HTML. Durable receipt is generic operation/retrieved timestamp/verified/no provider-metadata persistence; owner-entered exact argument is part of review journal, excluded from model context. Local disconnect revokes independently and removes protected grant, pending work and retained audit result. It does not assert provider-side token revocation.

## Local profile and proof

Local configuration uses `wrike.enabled`, `expected_subject`, `expected_wrike_account_id`, `client_id`, `api_host`, `expected_schedule_id`, `account_context: expiring-owner-oauth`, `existing_work_schedule_entitlement: true`, `metadata_retention: transient-only`, independent `VANCE_WRIKE_ENCRYPTION_KEY`, and `operations: ["wrike.schedule.get"]`. No credentials in profile. There is no live credential-import or OAuth enrollment UI; the connection guide describes requirements only. An eligible separately trusted admission and live provider/owner verification remain external prerequisites.

Fixture evidence command (Windows checkout):

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_wrike_provider test_pilot_wrike_workflow test_wrike_owner_profile test_read_provider_registry_contract test_pilot_connection_directory -q
```

16 focused tests passed, including direct loopback HTTP exact method, destination and params; expiring scope/target/actor/grant rejection; assignment/metadata drift; review digest and transient output fence; independent local revocation; no provider literal in journal/model history; independent profile/minimized key checks. All credentials and responses synthetic. No provider contact.

Actual owner-local Chrome fixture:

```powershell
.venv/Scripts/python.exe ops/test_voice_studio_wrike.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/wrike-browser-proof-a
```

PASS: all five stages complete: entitlement/setup guide and masked chooser without HTTP, exact reviewed four GETs, closed literal desktop/mobile panel with explicit unknown capacity and no actual availability, closed session, strict owned Chromium closure (11 active processes to zero, graceful close, no forced termination). No model calls, real provider calls, spend, or provider literal in SQL/browser storage. See ignored local evidence `.vance/wrike-browser-proof-a/report.json`, two screenshot PNGs and `browser-ownership-*.json`. Ten prior YouTube, Microsoft Lists and Outlook Calendar workflow tests also passed. No live entitlement, consent or production-readiness claim.
