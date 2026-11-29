# Finite recurring local visual reminders

In normal or Offline owner Studio, open **Reminders → Manage recurring
reminders → New recurring reminder**. Give literal reminder text, daily or
weekday frequency, exact local time, inclusive start/end dates, and explicit
daylight-saving choices. The saved IANA timezone is shown. Review every
selected civil date, local offset and UTC instant before confirming. A
repeated local time can use the first or second occurrence; a nonexistent
minute is explicitly skipped, never shifted. The current pilot supports at
most 31 civil days per series, eight active and 32 retained series. It
does not automatically extend or renew a series.

Each reviewed series has immutable occurrence identities/dates and a
durable transition journal. The current normal/Offline Studio host polls
the local visual notices without model or external worker. Each valid due
occurrence appears only in its verified window, subject to quiet/contact
settings and current context. Missed older occurrences expire on rejoin,
not a catch-up burst. Mark read acknowledges only the exact local notice.
No automatic spoken alert, phone notification, carrier send, Calendar
event, background OS monitor, or external work is created.

Review **Stop future** to cancel only not-yet-raised occurrences. An
already-due notice remains until marked read or expired; stopping a series
does not pretend the earlier notice was retracted. Review **Delete settled
series history** only if no active, scheduled or due occurrence remains.
This atomically removes the exact active local series/occurrences/events
and retains a content-free identity tombstone to prevent replay; it does
not remove backups or prove erasure outside this journal. This frees the
retained capacity. Scope/epoch/zone changes fence activation. Private
Company and crew contexts cannot see or mutate these records. The review
is one-use, 90 seconds, with an atomic current plan/occurrence digest;
changed time, state, zone or expired confirmation fails closed.

The original one-time local reminder journal and provider schedules remain
separate. Their existing conversational agenda/status does not enumerate
recurring series; use the explicit recurring list for those dates until an
integrated conversational agenda is verified.

## Verification

Eight focused tests (2.532s) and 18 related series/agenda/checklist status
tests (43.688s) passed. DST repeated/missing and weekdays, exact material
review, crossed due time before confirmation, stale/replay, epoch/zone,
quiet/priority/private/peer, invalid material, delayed Offline rejoin,
one due event per identity and capacity recovery through exact settled
deletion were exercised. Six actual standalone panel V8 groups passed.
Existing one-time reminder-entry nine groups and snooze controls/wire
also passed after separating their assertions from interleaved unrelated
UI functions; their old literal lifecycle substring was stale, not relaxed
with respect to the original required retirement/synchronization controls.

Actual authenticated Chrome disposable normal/Offline owner
`.vance/studio-reminder-series-20261130-2/report.json` passed five stages:
four exact reviewed daily occurrences in CST/UTC, cancel+stale replay and
mobile 390px; one due notice, stop three future while preserving the exact
already-due occurrence, mark read and delete settled history/tombstone;
separate weekday series, simulated three-day gap, two expired and one
current occurrence, all-day quiet suppression, private hide and normal
return to the exact same due identity, Mark read and no catch-up or duplicate
due event. Independent one-time reminders, tasks, memories and carrier
schedules unchanged; zero model/provider calls and $0. Strict Chrome
11→0 and eight runtime hashes unchanged. First attempt stopped on a harness
assertion that the entire notice region should disappear after read; the UI
correctly preserves a short acknowledgment status with no due card. The
original result and strict cleanup are retained; corrected fixture checked
empty due list + exact status, no runtime change, and passed. No real owner
data, physical power outage, real hearing or handset was tested.

Exact source-only archive `460ed6837fc66e414b8bcb44063af4ecfbf498ff`:
370 runtime byte matches, 35 related tests in 76.828s, build 2.421s, exact
wheel import. SHA256 `f996ab987c6802327d15ee58dc999f60edf36c2e4bf7b3d81a0ec6c705a77696`.
Report `.vance/archive-recurring-reminders-20261130/report.json`.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_studio_reminder_series test_pilot_studio_reminder_agenda test_pilot_studio_local_checklist_status
.\.venv\Scripts\python.exe ops/test_voice_studio_reminder_series.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/reminder-series-NEW
```
