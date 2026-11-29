# Ask for a local reminder agenda by day

In normal or Offline owner Studio, say or type **“What local reminders do I have today?”**, **“Show my local reminders tomorrow”**, **“What's on my local agenda today?”**, or **“Show my local reminders for 2026-12-02”**. VANCE reads the actual current reviewed local reminder journal with no model call, no external calendar check, no notification or action. The answer explicitly distinguishes this local list from connected calendars or external tasks. Ambiguous “What do I have today?” and mixed or quoted work requests remain the ordinary model/connected workflow; syntactically explicit invalid dates receive a focused date clarification instead of model guessing.

Today/tomorrow uses a single captured host clock and the owner's exact saved IANA local calendar date (not the UTC day or a fixed 86,400-second offset). Filter only active, reviewed, intact local reminders with original due date or saved effective snooze-resume date on the selected local day; show original exact due time and snooze status separately. No completed/canceled/expired, no inferred availability. Bounded first three items with exact Manage reminders direction if more match. Longer original texts stay in Manage rather than being silently truncated. Contact settings still govern due notices; the explicit read doesn't tick, unmute, send, mark read, cancel or otherwise mutate schedules. Company/private denied.

Five targeted tests and 20 related source regression tests passed (39.399s), including midnight vs UTC, DST repeated times, snooze crossing a day including elapsed snooze, status and quiet policy, exact-date rejection, ordinary mixed/ambiguous route, normal and Offline model bypass. Actual authenticated Chrome `.vance/studio-local-agenda-20261130/report.json` passed six stages: three actual owner reviewed local reminders, exact today/tomorrow/ISO queries with distinct CST times and no other rows, private generic denial, Offline rejoin, unchanged original task/reminder rows, zero model/provider/carrier, 390px and strict owned Chrome 11→0 with source hashes unchanged. No actual owner reminders, human listening, live calendar or spend.

Exact source-only archive of `ff0d39629732fa8e6437c0c322643732bcdd2e3a`: wheel built and imported from the exact revision, 360 runtime byte matches, 33 relevant tests passed in 80.787s, build 2.625s. Wheel SHA256 `84a1c6b18305b2b684ea07cec2e104764ecc18ed55b7c07d6acb644c0e460d39`. Report `.vance/archive-local-agenda-20261130/report.json`.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_studio_reminder_agenda
.venv/Scripts/python.exe ops/test_voice_studio_local_agenda.py --output .vance/local-agenda-NEW
```
