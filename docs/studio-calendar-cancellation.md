# Owner-selected personal Calendar cancellation (fixture-only)

This is a deliberately narrow destructive-action contract, **not a live Calendar feature**. Normal production startup does not instantiate the cancellation service; only explicit disposable fixture injection does. The established `calendar.create`, read and reschedule paths stay available according to their existing admission policies. No new consent, credentials, public ingress, real Calendar action or paid service was used.

## Operator path and authority

1. From an authenticated normal owner conversation, request and independently review an exact Calendar list (e.g. “Plan my day today”). The verified result must be current, complete, positively available in the same browser and scope. Private, company and offline sessions cannot begin this workflow.
2. Select the exact eligible event in saved Activity. Only an unchanged, future, no-guest, timed personal event in the primary calendar created by an earlier VANCE action with separately proved owner approval can qualify. The selected current event version must agree with the unique original central creation receipt and encrypted provider journal; same titles, third-party-created events, prior reschedules, changed event versions and pending/uncertain conflicts are insufficient. No fuzzy target selection.
3. See the exact title and original start/end; explicitly acknowledge the removal in the selected-event form. This submits a proposal only. Review the exact event ID, summary, current ETag and dates; a separate “Approve event removal” authorizes that immutable payload. A stopped speech turn is not event cancellation.
4. Recheck account, scopes, owner/session/source/review and current provider event identity before dispatch. Persist the central issuing state and reserve the encrypted operation journal *before* the exact bodyless conditional DELETE of the primary-calendar event ID. The request sends `If-Match` with the approved ETag and `sendUpdates=none`. A 412 changes nothing and is never retried automatically.
5. A 204 records provider acceptance, not completion. Independently read the same resource. Only an exact cancelled-resource tombstone, or an exact 410 `global/deleted` response to that resource GET, can verify cancellation. 404 is ambiguous. A timeout after dispatch never authorizes a second DELETE. A lost-response case can establish that the event is cancelled, but cannot claim VANCE's request was accepted. Preserve that distinction in the receipt and normal reply.
6. An uncertain outcome can be explicitly checked in the same authorized context from Activity. The original exact operation is leased, read-only rechecked and settled if possible; acceptance remains distinct from observation. This uses one exact GET, never a replacement DELETE. All usual grant and protected original-evidence checks still apply. If protected evidence is missing, no action or recovery is exposed.

The internal operation is excluded from model tools and generic connector capability catalog. Carrier text, arbitrary model proposals, unsolicited provider data and generic queued work cannot create or approve cancellation. No attendees or notifications are added or changed by this contract. It is not a general event-deletion feature.

## Provider contract references (official)

- [Conditional Calendar modifications](https://developers.google.com/workspace/calendar/api/guides/version-resources): `If-Match` supports conditional deletion; a changed ETag returns 412.
- [Events.delete](https://developers.google.com/workspace/calendar/api/v3/reference/events/delete): bodyless delete, explicit update-notification parameter and empty successful response.
- [Calendar API errors](https://developers.google.com/workspace/calendar/api/guides/errors?hl=en): documents the 410 `global/deleted` result. Other ambiguous errors do not prove cancellation.
- [Calendar event resource](https://developers.google.com/workspace/calendar/api/v3/reference/events): cancelled event representations may only preserve identifiers, and may later disappear. This is why absence alone is not enough.

These documents establish the intended API contract, not that an actual Google tenant or the owner's production grant has demonstrated it. Live admission, genuine consent, protected credential provisioning, and independently controlled live conditional-write/readback evidence remain separate unresolved gates; do not enable live cancellation based on disposable fixtures.

## Test commands

Run from the existing checkout (Windows PowerShell, existing virtual environment):

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_calendar_cancel_provider.CalendarCancelProviderTests test_pilot_studio_calendar_cancel.CalendarCancellationTests test_pilot_studio_calendar_reschedule.SelectedCalendarRescheduleTests test_pilot_studio_calendar_reminder.CalendarEventReminderTests test_pilot_studio_combined_day_plan.CombinedDayPlanTests test_pilot_google.GoogleTests -q
```

The above regression passed **110/110** (28.582 seconds). Unit and actual owner runtime tests verified exact source rejection, separate approval, durable issuing/reservation, pre-dispatch scope revocation, one conditional DELETE, independent exact readback, unchanged same-title neighbor, duplicate suppression, ambiguous 404 and explicit GET-only recovery. The separate browser harness is `ops/test_voice_studio_calendar_cancel.py`; it uses actual authenticated Chromium and disposable provider state, not a real Google account. Its full final acceptance evidence is recorded separately from this regression rather than inferred from unit success.

Additional host regression cases for stale source/absent fixture service, erased protected creation receipt and provider version changed after approval passed; all **8/8** current host tests (5.374 seconds) passed.

## Final browser evidence

```powershell
$out=Join-Path $env:TEMP ('vance-calendar-cancel-browser-'+[guid]::NewGuid().ToString('N'))
.venv/Scripts/python.exe ops/test_voice_studio_calendar_cancel.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output $out
```

Final actual authenticated browser run passed both cases, source hash unchanged across 22 pinned source/test assets, and strictly verified owned browser closure (~6.9 seconds). Case 1: exact original event selected, explicit removal consent, separate action review, one conditional DELETE, independent cancelled-resource verification, unchanged same-title neighbor. Case 2: accepted deletion / ambiguous 404 stayed uncertain, selected explicit read-only recovery verified the original resource with one GET and zero duplicate DELETE. No model calls, no real provider calls, $0. Report directory: `vance-calendar-cancel-browser-6bbe961a896a49298833ab9c943107c2` in the local temporary folder; three screenshots include the mobile consent form, exact separate review, and uncertain recheck. Earlier browser trials failed to settle the current Activity selection before opening its detail; final harness waits for the actual finished review worker and the exact terminal Activity row and allows a bounded detail reopen. No product action or provider retry is performed by that harness correction.
