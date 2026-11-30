# Reviewed connected daily plan

VANCE now supports one clear connected planning interaction in **normal authenticated Studio**:

- “Plan my day today” (or simply “Plan my day”)
- “Plan my day tomorrow”
- “Show my daily plan on 2026-12-02”

The request resolves the exact civil day/year in the saved owner IANA timezone from the journaled intake timestamp. It prepares a single read-only review of the **primary Calendar** for the two exact local midnights, including distinct UTC offsets across DST. An invalid or ambiguous day boundary, mixed command, unmarked/private/peer/Offline/carrier context cannot authorize this connected read. A missing Calendar scope in an otherwise current normal session yields an explicitly incomplete local-only plan, not an inferred Calendar answer; the existing Offline “local plan” command remains separate.

## Owner experience and evidence

Approve the exact Calendar read independently. When that read finishes, Studio presents one daily plan with distinct sections:

- **Calendar events:** current verified selected primary calendar page, exact retrieval timestamp, complete/partial/stale/unavailable status. The existing Calendar receipt renderer presents actual events and exclusive all-day dates; all returned event identities and times are checked against the exact reviewed range. A malformed or out-of-window row cannot create a completeness claim. The view never infers free time or asserts coverage of other calendars.
- **Local checklist:** current timestamped snapshot of open, saved owner-entered date-only checklist items. Completed and differently dated items excluded; the existing bounded local plan includes overdue/undated counts outside today's selection as appropriate. Missing or damaged data is explicit.
- **Local reminders:** current one-time and recurring active occurrence snapshot, original due times and snooze/notice states, independent coverage and contact policy. No claim of external notification delivery or work completion.

Local records are read in the same current scoped snapshot, not duplicated into Calendar receipts, tasks, memory or conversation history. The Calendar read itself follows the normal durable reviewed executor and independently saved source evidence. Calendar and local freshness are separate; fetching status updates the local snapshot without rereading Google. Missing/failed/partial/stale Calendar data does not turn into “you're free.” The combined view retires on a new turn, new conversation focus, boundary action or leaving the session; explicit work receipt history remains separate. No scheduling, new notification, automatic provider write or model interpretation is performed.

The initial scope is primary Calendar only, exact day dates, existing local reminders/checklist only; connected task apps, free/busy checks, multi-calendar coverage and automated prioritization are intentionally not claimed.

## Verification

- 15 focused fixture cases across actual local-review runtime: exact DST date/offset/year, independent approval and provider GET, private peer/Offline/carrier and stale scope/date boundaries, invalid/mixed/stripped source, separate local freshness, partial/malformed/out-of-window/failed/stale Calendar, local-only fallback redaction, no new work or local content copies, old source retirement.
- Actual authenticated isolated Chrome: `.vance/studio-combined-day-plan-20261202-b/report.json`. Three screenshots, including a mobile view at 390 px. From an ordinary natural owner request, review exact tomorrow window, approve once, observe independently verified fixture Calendar events and separate current local checklist plus one-time/recurring reminders. Zero model calls after setup, zero provider writes, one fixture GET after review only, local records unchanged, mobile no horizontal overflow, source SHA-256 pins unchanged during the run, owned browser verified closed. No live Google call, physical hearing, or spend. Initial frozen-clock test used fractional seconds with provider ISO microsecond rounding and was corrected to an integral fixture clock; final test passed.

Reproduce:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_studio_combined_day_plan.CombinedDayPlanTests -v
.venv\Scripts\python.exe ops/test_voice_studio_combined_day_plan.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/studio-combined-day-plan-NEW
```
