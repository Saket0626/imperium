# Local Studio reminder snooze

The owner can postpone an exact **visible, due local reminder** using Snooze 10 min
or Snooze 1 hour in the Reminders panel. This is a reversible visibility control
on the original action, not a new action, a second due event, an automatic
notification, a recurring series or a change to the approved reminder date.
The [local reminder monitor](local-reminder-monitor.md) uses the same saved
visibility condition and remains read-only and generic.

## Exact owner contract

- The original reminder task, digest, due timestamp, verified receipt,
  due-recorded timestamp and 24-hour notice deadline stay unchanged.
- The host accepts only `studio-reminder-snooze` with the exact scope, action
  ID, digest, current snooze revision and minutes enum (`10` or `60`). It
  rechecks the authenticated normal owner session, current account epoch,
  exact verified reminder payload/receipt, privacy, mute, quiet/contact
  policy and the still-active due occurrence. No model proposal, voice
  inference or arbitrary text can authorize this mutation.
- A metadata-only `studio_reminder_snoozes` row pins the original occurrence
  and atomically advances its revision. The same transaction records one
  `studio-reminder-snoozed` activity event. No reminder text, email, contact
  name, audio or provider credential is copied into this journal.
- A stale or duplicate revision cannot extend the delay. The original notice
  window never extends, even when less than the requested delay remains;
  the control reports that insufficient time remains. An exact visible
  notice may be snoozed again only after the prior delay ends and a fresh
  revision is shown.
- During the delay, the due projection and generic read-only monitor suppress
  that notice. Manage can still inspect the original item, its current
  resume time and its distinct Snoozed state or explicitly mark it read or
  cancel. The return time is read from SQLite, not guessed from the browser
  clock. A normal authenticated rejoin before the return time does not make
  it visible. Afterward the same saved due occurrence can return when contact
  policy permits; the original expiry, cancellation, privacy and epoch
  checks still apply. There is no catch-up or duplicate due event.
- The normal status question "Which reminders are due?" does not include a
  currently snoozed notice. "Show snoozed reminders" reads the actual saved
  state and exact resume time. Natural snooze commands guide the owner to
  the exact local control; they do not directly select/change a reminder.
- Existing pre-migration monitor databases without the additive snooze table
  have no snoozed occurrences; monitor reads do not initialize or mutate
  that schema. Corrupt or mismatched snooze metadata returns unavailable
  rather than clearing a delay or presenting a misleading cue. Erased or
  stale original payloads cannot be displayed or changed through the snooze
  row.

## Evidence and reproduction

Use the existing local activity environment; no real provider, native model,
credential, paid service, spoken alert or device delivery is needed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_studio_reminder_snooze test_pilot_studio_reminders test_pilot_studio_reminder_plan test_pilot_studio_reminder_monitor test_pilot_studio_reminder_transport
node ops/test_studio_reminder_snooze_ui.mjs
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_reminder_snooze.py --output .vance/studio-reminder-snooze-replay
```

The integrated backend suite passed 25 tests (six new snooze policy cases and
19 prior reminder/plan/monitor/transport cases). The new actual authenticated
loopback WebSocket closed-payload/replay case passed separately. The initial
isolated test suite incorrectly expected the ordinary read-only Store
connection to set SQLite's `query_only` pragma; the fixture was corrected to
use the monitor's actual `mode=ro` plus `query_only` snapshot. This exposed no
runtime mutation. Ruff and targeted mypy also passed. After the final code
review, the extended two targeted expiry-boundary, backwards-clock and
erasure cases passed (112.539 s under severe host contention; no performance
claim). The local log is `.vance/studio-reminder-snooze-final-targeted.txt`.

The deterministic UI control/wire fixture passed using the current production
JavaScript blocks and a minimal DOM in V8. It verified the two exact controls,
revision-matched result, no fabricated resume time, stale detached click,
private-context clearing, malformed values and unchanged read-ACK envelope.
Node was not available on the current host PATH; the same test function
ran in available V8 with equivalent assertions. The reproducible Node fixture
is `ops/test_studio_reminder_snooze_ui.mjs`; local result is
`.vance/studio-reminder-snooze-ui-contract-20261127.json`. This is not a
browser-render or listening test.

The first real Chromium execution ended at the opening handshake before any
owner action. The sanitized record is
`.vance/studio-reminder-snooze-chromium-20261127/opening-failure.json`. Other
package checks were running with unusually slow host scheduling; the cause
was not independently isolated. The old shared Chrome profile prefix also
prevented exact attribution of an observed time-correlated process tree;
cleanup of that attempt is unverified, and no ambiguous Chrome process was
killed. A later retry used a uniquely marked Windows-owned Chrome Job and
failed before `DevToolsActivePort` or any owner action. The original exact
ownership marker recorded cleanup unverified after a root-close timeout;
a separate postcheck confirmed the exact PID and profile were absent. The
original failure remains preserved in
`.vance/studio-reminder-snooze-owned-chromium-20261127/`. Subsequent attempts
also preserved opening/review and root-handle teardown failures, as recorded in
[the disposable browser ownership record](studio-activity-layout.md).

### Final actual Chromium acceptance (2026-11-28 local time)

The initial final retry `.vance/studio-reminder-snooze-final-20261128/partial-report.json`
proved the exact review, initial snooze, monitor idle, separate rejoin and
Company private hiding. Both owned browsers closed strictly, but the fixture
timed out at the expected resume. The cause was independently reproduced using
the actual local journal, `LocalVoiceSession`, reminder projection and read-only
monitor. The rejoined fixture used a 180-second session lifetime while its
injected journal clock advanced by 600 seconds. At the exact resume the original
reminder and single due event were intact and the monitor was ready, but the
session had correctly expired and no projection was authorized. The same
sequence with the existing supported 1800-second session lifetime kept the
session active and returned exactly one due notice. See the ignored
`expiry-diagnosis.json` in that failed run's folder. No production expiry or
reminder policy was changed; only the second test room requests the longer
session, while the common room's normal default remains 180 seconds.

The corrected actual Chromium run **passed** all gates:

- `.vance/studio-reminder-snooze-lifetime-fixed-20261128/report.json` and three
  screenshots prove one exact reviewed local reminder, one due occurrence,
  two snooze controls (10 minutes then 1 hour), rejoin persistence, Company
  private hiding, same occurrence resurfacing at the original exact resume,
  and one explicit Mark read.
- The actual journal expiry `1795854681` exceeded exact resume `1795853481`;
  the session remained active and its host projection returned precisely the
  original due action at that clock. No duplicate due occurrence, schedule,
  carrier task, delivery, monitor write, or expenditure was created.
- Both separate owned Chromium jobs acknowledged `Browser.close` and recorded
  completed bodies, 11 total process associations each, zero active final
  processes, root wait 0, root exit 0, no forced termination and
  `verified_closed: true` in their individual ownership markers. Earlier
  failed markers and partial reports remain unchanged.

This is actual browser/loopback/fixture acceptance, not production owner use or
a physical listener/device-delivery test.
