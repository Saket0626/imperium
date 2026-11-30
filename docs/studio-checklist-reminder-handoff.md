# Checklist to reviewed local reminder

In normal or Offline owner Studio, open **Activity → Local checklist →
Open local checklist**. On an open item, **Prepare local reminder** opens a
new, separately editable local reminder draft. Its exact displayed checklist
title and optional planning date are copied, but the time is blank. An
undated item gives a blank date and time. This eliminates retyping a task
when it actually needs a notice, while keeping a checklist planning date
distinct from a reminder schedule.

Choose the date and local time and edit the reminder text if desired. **Check
time** validates the selected wall time in the owner's saved IANA timezone,
including ambiguous or missing civil times. **Request exact review** is the
existing real owner-local reminder text-turn request. Nothing is scheduled
until the existing separate exact durable action review is approved. The
verified outcome is a local visual reminder only; there is no text, call,
external task, or provider notification. A reminder is independent from its
source checklist item: editing/completing/deleting the checklist item later
does not change or cancel the reminder, and approving a reminder does not
mark the checklist item complete.

The handoff is a literal draft from the selected displayed checklist snapshot,
not a newly refreshed item or a durable checklist-to-reminder link. The
normal checked browse already carries the authoritative planning day and
timezone and exact scoped item; only a still-current visible open-item row
can prepare the draft. Detached/filtered rows, stale generation, retired
scope, completed rows, unavailable local reminder controls and existing
in-progress reminder drafts do not open or replace a draft. The current
reminder entry binding independently verifies the same scope/generation/
timezone before filling. The actual clock selection/check and exact action
approval continue to use existing host and executor gates. Date/title copies
stay in the local draft until its explicit ordinary owner submission; no
parallel action, new host wire command, durable link, auto-time, scheduling
or model invocation is added. An unrelated unsent chat composer is preserved.

Cancel, leaving the session, hidden/retired scope, or another generation
clears the in-memory form as with the existing reminder entry. Expiry and
one-use approval still operate on the real local reminder review, not a
checklist click. A closed or uncertain review is never treated as a saved
reminder before the verified local outcome.

## Reproduce

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest -q test_pilot_studio_local_checklist test_pilot_studio_local_checklist_status test_pilot_studio_local_plan test_pilot_studio_reminders test_pilot_studio_reminder_entry test_pilot_studio_reminder_agenda test_pilot_studio_reminder_series_status
.venv\Scripts\python.exe -m unittest -q test_pilot_studio_checklist_reminder_handoff
.venv\Scripts\python.exe ops/test_voice_studio_checklist_reminder.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/studio-checklist-reminder-NEW
```

The existing standalone production-source JS test files
`ops/test_studio_local_checklist_ui.mjs` and
`ops/test_studio_reminder_entry_ui.mjs` contain new exact snapshot/handoff and
prefilled-draft groups alongside their previous tests. All 13 checklist and
11 reminder-entry V8 groups passed; they distinguish invalid/retired scope,
no extra clock, exact literal copying and no mutation/dispatch from a click.
The final related seven-module Python suite passed 40/40 tests (171.900s);
Python Ruff formatting/check and diff checks passed.

The new independent host test passed one two-mode workflow test (normal and
Offline; 1.170s), proving exact owner-local wall-time review, no task on
time-check, literal title and chosen time in the ordinary separately reviewed
action, one confirmed local notice, and a later independent checklist
completion neither cancelling nor changing that notice. No model or provider.

## Actual integrated browser evidence

`.vance/studio-checklist-reminder-20261202-2/report.json` (SHA256
`2a16b9253f916d211a66df146eae1a8edc930e438d7f57fe23a3cba381e4c8c2`)
completed all four product stages and strict Chrome closure, with **15/15**
source hashes unchanged. Actual authenticated normal and Offline Studio each
selected a saved dated item, preserved its exact title including quotes,
Unicode and literal markup, copied the planning date and no clock, denied
detached selection and replacement of an active draft, copied an undated
item with blank date/time, canceled without creating anything, rejected blank
time, checked a chosen 13:45 local minute as exact offset/UTC, and preserved
an unrelated unsent composer. Only the subsequent explicit request opened
the exact real local action review; approval saved one verified local visual
reminder per mode at the selected instant. Checklist items/schedules and
other local data remain unchanged except each new verified reminder and its
ordinary action receipt. Zero model, provider or carrier calls and $0 spend.
Four actual 390px screenshots include the literal prefilled form and separate
review in both modes; all four were visually inspected with no
overflow. The earlier `.vance/studio-checklist-reminder-20261202` attempt failed
before product assertions on an early harness global reference and retained
an unaccepted Windows shutdown timeout marker; an independent later root/PID
and exact-profile absence is recorded without retroactively granting closure.
The corrected current workflow and its separate strict closure passed; no
physical hearing or external delivery claim.
