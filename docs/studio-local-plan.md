# Owner-local dated checklist and daily plan

VANCE can answer an explicit, authenticated local planning question in normal or
Offline Studio. This is a quick read of things the owner has already saved, not
model-generated prioritization or a connected Calendar/Google Tasks check.

Try:

- “What local checklist items are due today?”
- “Which open local checklist items are due this week?”
- “Show my local checklist items due on 2026-12-01.”
- “What's overdue on my local checklist?” or “Show my undated local checklist items.”
- “What's on my local plan today?” or “Show my local daily plan tomorrow.”

The date lanes support today, tomorrow, this week, next week, the next seven
days and an exact `YYYY-MM-DD` date. A named week runs Monday–Sunday; the rolling
week includes today and the following six days. Results show exact inclusive dates.
One host-clock sample and the saved IANA timezone determine the owner's local day.
Invalid dates are clarified without a model call or mutation. Overdue means an
**open** item with a saved date before the owner's local today, not a missed
notification. Completed and undated checklist items are excluded from dated
results; an undated view includes open undated entries only. At most three
matching checklist titles are presented, with counts and a route to the full list.

The combined local plan reads checklist entries, one-time reminders and finite
recurring reminders in a single scoped database snapshot. The sections distinguish
date-only owner-entered tasks from active reminder occurrences and label the
original due time, scheduled versus due/posted versus snoozed state, and resumed
time independently. The maximum is three checklist and three reminder entries;
quiet/contact policy, missing or damaged receipts and partial coverage are reported
without claiming a notification was displayed. Today's plan includes separate
counts of overdue and undated open checklist entries outside the dated selection.
No new reminder, new schedule or effect occurs. A repeated wall clock carries
its UTC offset; cross-midnight snoozes preserve the original due date.

The exact whole-turn local intent leaves ordinary conversation, mixed or quoted
commands and generic connected-task planning on their previous route. The existing
owner-local checklist turn boundary positively binds marked normal/Offline
session origin, owner, account epoch, context generation, exact generating input
and no competing owner context. Company/crew/carrier/unmarked/peer sessions cannot
read these lists through the lane. The answer is ephemeral display/playback data;
only the existing content-free checklist history marker is journaled, never the
literal checklist or recurring reminder titles from this read. Existing review,
completion, dispatch and notification policies do not change.

## Verification

- Source tests: final 24/24 in 11.266 seconds, `test_pilot_studio_local_plan` (exact grammar, actual normal/Offline
  runtime turns, local midnight/weekly selection, completion exclusion, partial
  receipt coverage, cross-midnight snooze, quiet/Company boundary, no durable copy,
  no provider/model/tick/effect), existing local checklist/status and reminder
  agenda/series status regression.
- Actual authenticated Chromium normal and Offline: `ops/test_voice_studio_local_plan.py`.
  Final `.vance/studio-local-plan-20261201-2/report.json` has all three stages,
  source pins unchanged within the run. Three screenshots include the compact
  normal/Offline plan and a 390px mobile dated checklist. The preceding verbose
  layout was also tested at `.vance/studio-local-plan-20261201/report.json`;
  the final version removes repetitive date labels while preserving facts.
  Uses only reviewed synthetic local records, actual Studio chat and receipt
  acknowledgment, separate date and daily-plan views, responsive mobile proof,
  immutable work/checklist/notification snapshots, zero model calls and provider
  calls after setup and strict owned browser closure. No real-account access or
  physical hearing is implied.

Reproduce using the existing environment:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_studio_local_plan test_pilot_studio_local_checklist_status test_pilot_studio_local_checklist test_pilot_studio_reminder_agenda test_pilot_studio_reminder_series_status
.venv\Scripts\python.exe ops/test_voice_studio_local_plan.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/studio-local-plan-NEW
```
