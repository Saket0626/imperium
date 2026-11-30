# Add a local checklist item from the Studio composer

In the normal or Offline owner Studio, type one of these:

- `Add Buy batteries to my local checklist`
- `Please add "Prepare café slides" to my local checklist for tomorrow`
- `Add "Pack for the trip" to my local checklist on 2028-02-29`

Send opens an editable local checklist entry in Activity. **It does not
save an item.** Check or edit the exact title and optional planning date,
select **Preview exact item**, and separately select **Save exact item**.
Cancel before confirmation leaves the saved list unchanged. A planning date
does not schedule a reminder, calendar event, notification or external work.

The explicit whole-composer grammar supports unquoted titles and exact double-
quoted titles, no inferred priority or arbitrary natural-language dates.
Relative today/tomorrow resolves from the existing bounded local checklist
browse, whose planning day is read from the owner's saved timezone and host
clock, never the device clock. The exact date is visible in the form and
separate review. Ordinary questions, mixed commands, unrelated app requests
and unsupported phrasings are not intercepted by this literal entry shortcut.
There is no new conversational model response policy.

The initial request is only the existing scoped browse; no composer content
leaves the browser before the owner requests the ordinary exact item preview.
The unchanged original composer remains until the matching browse opens the
editable form. An invalid exact date, unavailable/private mode, canceled or
expired browse, full list, changed composer, new turn, hidden document or
retired binding cannot consume it. Unsent text typed while reviewing remains
independent of checklist review/cancel. Existing normal/Offline owner
scope, generation, epoch, exact-digest review, separate one-use confirmation,
durable atomic write and no peer/company/crew/provider authority are unchanged.

This is a local checklist, distinct from Google Tasks and Microsoft To Do;
no provider/model request is needed for the explicit local composer shortcut.

## Reproduce

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_studio_local_checklist test_pilot_studio_local_checklist_status test_pilot_studio_local_plan
.venv\Scripts\python.exe ops/test_voice_studio_local_checklist_composer.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/studio-local-checklist-composer-NEW
```

The existing `ops/test_studio_local_checklist_ui.mjs` also exercises the
actual standalone panel's exact literal grammar, host day resolution, local
browse-only prefill and unchanged review/cancel, stale response and unavailable
scope behavior.

## Evidence and remaining fixture-cleanup limitation

- **15/15** related Python source tests passed (50.237s), including exact
  review, local status, daily plan and owner/Offline boundaries. The actual
  standalone panel passed **11/11** V8 test groups; Studio and voice JavaScript
  parsed successfully. Python Ruff checks and `git diff --check` passed.
- Actual authenticated normal and Offline Chrome, disposable owner and real
  local SQLite, `.vance/studio-local-checklist-composer-20261201-3/report.json`:
  **five product body stages passed**. Delayed local browse did not consume a
  subsequent composer edit; invalid date made no request; tomorrow resolved
  to the exact host-local date; the new item remained unsaved through
  prefill/review; cancellation preserved unrelated unsent text; one separate
  reviewed edited item per mode was written exactly once. Company refused
  before browse/model and retained the original text. Zero model calls for
  the shortcut; no provider traffic, spend, or collateral local data changes.
  The 390px mobile viewport was active before submission: verified actual
  automatic scroll to the form, no horizontal overflow; visually inspected
  actual normal/mobile form and review screenshots in the evidence directory.
- The first browser attempt failed due to an early harness DOM reference
  before app load; corrected in the test harness. The following two runs
  reached every product assertion but both exited nonzero during the shared
  Windows browser job cleanup. Their original incomplete reports and markers
  remain intact. Each job reported active processes zero and root exit code
  zero but root wait 258 (timeout), so **strict browser closure is not
  accepted**. Independent postchecks for the first two launches report
  original root and exact profile process absent. The third run initially
  showed the exact owned process via CIM/tasklist; subsequent exact profile
  process count became zero, and a targeted termination check returned
  "no running instance" although CIM still listed the original PID. The
  latest temporary fixture profile was left untouched. See the bounded
  `browser-closure-postcheck.json` and `browser-closure-final-postcheck.json`
  in those output directories. No unrelated process was touched and no
  live account or external effect was involved.
