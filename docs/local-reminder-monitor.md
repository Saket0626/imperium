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
- Choose **Open Local Essentials** to open the existing private owner
  workspace with local reminders and other model-free controls. It does not
  start the conversational model, recognition, native speech, provider
  credentials or dispatch. This is useful when you only want to read or
  manage a local due reminder. A separately selected installed system voice
  may still read text; no microphone or native voice engine is started.
- Choose **Open Studio offline** to open the regular offline private owner
  interface with local model/voice capabilities and no provider credentials
  or background dispatch. Both choices use existing Studio Reminders controls
  for reading, acknowledging or cancelling an exact item. Neither opening
  request is a delivery receipt. The monitor never picks a mode or starts it
  automatically; both buttons are disabled while one requested launcher lives.
  Use that Studio's own Leave / stop controls.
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
## Local Essentials launch fence and verification

The new button invokes the existing installed activity-environment Python and
`ops/run_offline_essentials.py` directly, with the exact selected owner account
and resolved configuration, the existing allowlisted isolated environment,
and a transient private DB/route/account admission fingerprint. No provider
credentials/proxy variables, model/voice options or reminder contents are
passed. The monitor rechecks current unlocked desktop, selected DB and
route/epoch immediately on the click; the separate no-model launcher
independently reconstructs the same opaque fingerprint under the existing
Studio and dispatch-worker locks, and rechecks it immediately before spawning
the private loopback browser host. Stale admission, changed route or database,
locked desktop or existing child cannot start this path. No credential or
reminder authorization follows from the fingerprint. The original regular
Offline selection remains unchanged.

The actual synthetic-only fixture proof used an existing separately approved
local reminder due at the real test clock. Native hidden Tk showed the generic
cue after explicit Start, without a due occurrence or acknowledgment. The
actual button constructed the exact isolated launcher command; the test
redirected only the `--open-browser` handoff into its own owned muted Chromium.
The no-model launcher independently admitted the same fixture account/fence,
and the authenticated private Local Essentials workspace showed the exact
scheduled reminder. Exactly one local due occurrence was saved inside Studio;
no read mark, provider effect, text, call or external schedule was created.
Explicit Leave retired the child, Chrome, port and private session link, and
both monitor launch choices became available again. All four stages passed,
launcher-ready 0.906s (test observation, not a startup guarantee), nine exact
source hashes unchanged; no real owner launch or spend. Evidence:
`.vance/monitor-essentials-browser-a-3063f62e/report.json`, SHA-256
`67c36be86f009ed067ea7ba30981d2a96cdfba3fcbd47b5332dfecd58c14f4f4`.
The screenshot shows only synthetic reminder text inside Studio; no real
owner state or session URL was retained. Physical owner perception is unverified.

**19/19** focused combined direct native monitor and Essentials launcher tests
passed (12.124s), including five new tests: explicit mutually exclusive modes,
locked/changed painted cue, failed spawn, exact sanitized command, and changed
DB/route fence refusal under existing locks before any child start. Ruff and
Mypy passed. To reproduce with disposable owner fixtures:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_reminder_monitor_essentials.MonitorEssentialsTests test_local_reminder_monitor_ui.MonitorUITests test_pilot_studio_reminder_monitor test_offline_essentials -v
$out=Join-Path (Get-Location) ('.vance/monitor-essentials-browser-'+[guid]::NewGuid().ToString('N'))
.venv/Scripts/python.exe ops/test_reminder_monitor_essentials_browser.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output $out
```
