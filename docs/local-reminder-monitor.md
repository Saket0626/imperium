# Local reminder monitor

The Windows monitor fills a specific gap in the bounded owner Studio: it can
stay open after Studio closes, and show a generic reminder cue when an exact,
previously approved local reminder becomes due. It requires no reasoning
model, speech model, credentials, carrier, server or public endpoint.

## Open it when you want reminders

The fifth Start Menu shortcut **VANCE - Local reminder monitor** is installed
and verified on the existing owner computer. Opening it does not start
monitoring; choose Start explicitly. The installer can recreate the shortcut
when the local activity environment and monitor script exist. It does not
launch the monitor or register a background service.

From the Imperium checkout, using the existing local voice environment:

```powershell
./.vance/activity-env/Scripts/pythonw.exe ./ops/vance-local-reminder-monitor.py --account YOUR_OWNER_ACCOUNT --device vulkan
```

Replace `YOUR_OWNER_ACCOUNT` with the account used by your existing VANCE
Studio shortcut. CPU is the default, and `--config` can select an existing
alternate owner configuration if needed. Do not pass a credential. The
monitor starts with monitoring **off**, then the locally signed-in user can:

- Choose **Start monitoring**. An enabled, verified owner route and existing
  private local state are required. The dedicated local crew profile is not
  an owner route.
- Leave the window open while using the computer, even after Studio ends.
  When eligible work is due, the only cue is **A reminder is ready**. The
  monitor shows no reminder body, count, ID, recipient, exact due time or
  connected account information. It does not play audio, raise a toast,
  bring the window to the foreground or contact a phone.
- Choose **Open Studio offline** to open the existing private owner interface
  with no provider credentials or background dispatch. Use its Reminders
  controls to read and acknowledge or cancel an exact item. The opening
  request is not a receipt; normal Studio session startup rules still apply.
- Choose **Pause monitoring** or close the window at any time. The monitor
  ceases checking and clears the cue; an explicitly opened Studio has its own
  stop controls. Nothing is registered at sign-in, and nothing is automatically
  restarted by the monitor. If the owner route, epoch or selected database
  changes, monitoring stops and requires a new explicit Start.

The app is designed for the same trusted, signed-in Windows account that owns
the existing local state. It is not a shared-terminal authentication boundary,
remote access or an unattended notification service. Do not share the private
local account or database. The window's content is hidden on Windows' secure
desktop; additionally, the app checks the input desktop before polling and
suppresses the cue if it cannot confirm its ordinary unlocked input desktop.
The lightweight snapshot refreshes every two seconds while the monitor is
open; policy changes clear the cue on the next successful refresh. Physical
lock/unlock and participant perception have not yet been demonstrated.

## Integrity and privacy boundaries

- The monitor opens `pilot.sqlite3` using SQLite `mode=ro` and `query_only` in
  a short snapshot. It never constructs a `Store` or `Pilot`, performs a
  migration, or holds a write lock. It requires the exact route and account
  epoch selected at start and never silently rebinds to later authority.
- It uses the existing Studio reminder payload/digest/receipt/erasure and
  private-action checks, so a row by itself does not establish a valid cue.
  The task's content is accessed transiently to validate the existing receipt,
  not retained or returned. The only backend result is `ready`, `idle`,
  `unavailable` or `retired`.
- A scheduled but due reminder can surface the same generic cue without a
  live Studio session. Expired, cancelled, acknowledged, stale and invalidated
  items cannot. Existing quiet hours, temporary preferences, channel gates,
  private company contexts and priority mute suppress the cue. A failed
  snapshot clears the prior cue rather than pretending it remains current.
- Local cue visibility does **not** mean a due event was journaled, a human
  saw the reminder, or a message was delivered. Only Studio's existing
  authenticated writer can record the due occurrence. The later exact
  acknowledgment is separate. Repeated monitor polls or process restarts
  do not create work or replay any external effect.

## Reproduce the isolated checks

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_studio_reminder_monitor test_local_reminder_monitor_ui
./.venv/Scripts/python.exe -m ruff check prototype/imperium/pilot/studio_reminder_monitor.py ops/vance-local-reminder-monitor.py prototype/tests/test_pilot_studio_reminder_monitor.py ops/test_local_reminder_monitor_ui.py
./.venv/Scripts/python.exe -m mypy prototype/imperium/pilot/studio_reminder_monitor.py ops/vance-local-reminder-monitor.py
```

The fixtures create a reviewed real local SQLite reminder using the existing
action contract; they close the Studio session, poll at the fixture due time,
and compare full selected journal tables before and after polling. A separate
real Python process checks the same saved due cue, exits, and checks again in
another process without mutating journal contents. The later Studio session
journals and acknowledges the same exact item once; the monitor then clears.
The tests also exercise quiet/privacy/mute, expiry, cancellation, erased
payload, unreadable state, account route/epoch change, invalid owner, missing
schema/config, and three actual hidden Windows Tk widget rehearsals. The
combined run with `test_pilot_studio_reminders`,
`test_pilot_studio_reminder_plan` and `test_pilot_studio_reminder_transport`
passed all 22 tests (30.266 s); Ruff and the two-file mypy check also passed.
The genuine current Windows input-desktop API returned available. Locked or
unavailable desktop and explicit offline launch boundaries use injected
desktop/child states; no actual owner monitor, Studio launch, credentials,
provider actions, external calls or costs are part of this proof.
