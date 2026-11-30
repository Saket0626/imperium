# Contact quiet hours and saved check-in schedule

VANCE already has explicit check-in opt-in through the authenticated text
thread or trusted local owner controls, pause-all, route/consent checks and
quiet-hour enforcement at scheduling and dispatch. The owner now has a
practical local Studio contact setting with a preview, and a clear view of
how saved contact rules affect the current Company check-in slot. This
does not add check-in opt-in, a worker, delivery or any other send authority.

## Quiet hours

In normal (Company off) authenticated owner Studio, including credential-free
Offline, expand **Company & memory → Contact quiet hours**. The panel shows
the actual saved range and account time zone, and current routine text/call
contact-rule estimates. Choose:

- **Off**: remove the standing quiet-hour restriction. Other contact rules
  remain; already-authorized contacts may become eligible when their own
  gates allow. This does not opt in to check-ins.
- **Daily time window**: choose start and end in the shown account time zone;
  overnight ranges are allowed. Equal start/end are not accepted in this
  choice, to avoid an accidental all-day restriction.
- **All day**: explicitly choose all-day routine quiet hours (existing
  equal-endpoint policy). This does not rewrite existing urgent-exception,
  temporary restriction, preferred-channel or other contact rules.

Choose **Preview rule change** for a hypothetical current routine-contact
evaluation using the existing policy function. Nothing is saved at preview.
Choose **Apply quiet hours** separately. The resulting stored time zone and
window must match the explicit choice; the exact current prior time zone and
two endpoint values are compared again under the existing owner/transport/
normal-scope/turn/idle/peer context gate and `BEGIN IMMEDIATE`. A conflicting
current setting is returned for another preview rather than overwritten.
Unchanged settings are no-op. Only `quiet_start` and `quiet_end` are updated
through the existing validated preference merge; the existing generic
preference audit records the exact two-field patch. No check-in consent,
schedule, reminder, approval, action, voice or model state is changed.

Preview results are bound to the exact choice and pending request; changing
the choice or context invalidates them. No automatic Apply or retry. Timeout
leaves the result unconfirmed, requiring refreshed saved settings. A late
receipt, stale scope/turn, hidden page, priority mute, private context,
revoked account, independent crew or End cannot recreate stale controls.
Quiet rules use the existing account-time-zone and wall-clock/DST decision
code. The local reminder monitor remains read-only and honors the existing
quiet rules; ordinary explicit inspections of a saved reminder are separate.

### Delayed trusted-time contact changes

The existing signed contact intake ordered temporary-pause edits but not
standing quiet-hour edits. A narrow shared intake check now compares a
trusted-time quiet edit with the latest prior quiet-hour or time-zone
preference audit (using the matching provider authored time when present).
An older or tied signed edit cannot overwrite the previously saved choice;
the existing superseded-intake result is used. A genuinely newer signed edit
and the ordinary authenticated intake path without a trusted send time retain
their existing interpretation. This uses the same generic `preferences-updated`
audit as the UI and trusted local account management; no new message or
consent mechanism. Temporary pause ordering and unrelated preferences are
unchanged.

## Saved check-in schedule

In current unmuted connected owner Company (not drycrew), the same panel
shows the current context's **Saved check-in schedule** instead of the global
editor. It displays Off, Needs fresh opt-in, or the saved cadence, weekday
when relevant, local time and schedule timezone, saved slot and analog link
marker. It evaluates the existing routine SMS contact policy at that
**saved** slot under current rules, e.g. blocked by quiet hours, channel
preference or temporary restriction. If the saved slot is already due/missed,
it explicitly does not predict another slot. This is not a live provider
health, route, grant, send or budget check, and exposes no provider IDs,
credentials, recipient or message body. Skipped/missed check-ins do not
accumulate. Fresh authenticated opt-in and the existing **Pause all
check-ins** control remain unchanged. Offline Company withholds connected
schedule metadata and cannot enable sends; settings are not silently
modified by opening that mode. Independent crew and drycrew have no new
control. Human priority remains independent.

## Verification (2026-11-30)

- Six focused direct tests passed: exact quiet preview/save/reset and no
  work/schedule mutation, scope/time-zone compare-and-set and unrelated
  voice settings, malformed/equal times, revoked owner, exact connected
  check-in saved-slot quiet conflict with Offline/private exclusion, and
  actual trusted-time Store intake (older/tied ignored, newer accepted,
  ordinary authenticated intake still effective). Overnight/DST policy
  behavior uses the existing implementation.
- The related policy, Company controls and Studio state suite passed all
  **51 tests** including the six focused tests. Its original exact
  ready/refresh equality assertion initially failed only on the new actual
  `quiet_hours.checked_at` timestamp; the test now checks that timestamp
  is nondecreasing and requires every other field to remain identical.
- Actual disposable authenticated normal/Offline Chromium A passed all
  five stages. Preview left preferences, audit and work unchanged; Apply
  stored all-day and exact 17:00–19:00; a concurrent saved-window edit made
  the stale Apply return changed; duplicate request made no additional
  audit or other write. Normal Company displayed the existing synthetic
  18:00 check-in slot as blocked by quiet hours; direct private save was
  refused and the existing Pause all control stopped the synthetic schedule.
  Offline changed its quiet hours without accessing the existing synthetic
  connected check-in schedule; mute, hidden return, actual account revoke,
  separate crew and End gates passed. Desktop and 320px mobile screenshots
  inspected; button height ≥44px and no horizontal overflow. All production
  source pins unchanged. Strict Windows browser closure: 11 active owned
  processes to zero, normal exit, no forced termination.
- Evidence `.vance/evidence/quiet-hours-20261130-a/report.json` (SHA-256
  `51e249b147c5bdf47ef3f418f1fd2ae8e9e7d03ec7eba8660e2db7a211897d0e`),
  source hashes in report, screenshots and closure marker. No actual owner
  schedule was created; all schedules, contact settings and account data
  were disposable fixture-only. Provider calls 0, model calls 0, $0 spend.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest -q test_pilot_studio_quiet_hours.StudioQuietHoursTests
.\.venv\Scripts\python.exe -m unittest -q test_pilot_studio_quiet_hours.StudioQuietHoursTests test_pilot_policy test_pilot_company_controls test_pilot_studio_state
.\.venv\Scripts\python.exe ops/test_voice_studio_quiet_hours.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/quiet-hours-20261130-a'
```

Use a fresh output directory to repeat. This verifies local settings, current
policy preview and saved schedule projection, not live contact delivery or
physical participant comfort.
