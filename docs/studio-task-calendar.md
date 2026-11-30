# Selected Google task → reviewed personal Calendar event

This reciprocal scheduling handoff uses the existing independently authorized saved Google Tasks read and the existing exact Calendar create operation. It does not modify or complete the task and never guesses an available time.

1. In the authenticated normal connected owner Studio, review one explicit Google Tasks list page. The existing connector independently verifies the account and exact list before and after reading the page. Only the current complete verified page from this same normal session is eligible. Partial, missing, stale, revoked or tampered reads are refused.
2. Open its verified saved Activity details and select the precise open personal root task by title, date-only due detail and exact task ID. Completed, child or truncated-title records are not selectable. Distinct same-title rows remain independent. The projection excludes notes and other unused data.
3. Select **Create Calendar event**. The ordinary editable Calendar form suggests only the literal task title and optional date-only due date, no start or end clock. The owner edits title/date if desired and explicitly chooses both clocks and the saved IANA time zone is displayed. Exact wall-clock gaps or repeated-time choices use the existing Calendar form check. There is no available-slot assertion or inferred duration. A task’s due date is not a schedule or reminder instant.
4. Request the separate exact Calendar review. Its immutable source action and task row digests are recomputed from the verified saved provider proof, exact owner approval, current source session/epoch and current independently authorized read grant with subject and exact list admission. Calendar scope and source freshness are independently checked at proposal, approval and dispatch. Generic correction can retire an unsubmitted action but cannot make a replacement without fresh source proof. Stale/erased/private/unavailable source, wrong row or revoked access cannot authorize Calendar creation.
5. The existing durable provider executor creates only the reviewed personal primary-calendar event, with empty guests and no invitations/notifications. Independently read back exact Calendar state before claiming success. Same source task and identical title/start/end cannot create a duplicate even after rereading the task; the ordinary unresolved Calendar write fence remains active. No Task mutation, email, auto-scheduling, or new provider consent.

## Fixture verification

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_studio_task_calendar.TaskCalendarTests test_pilot_google_tasks_workflow.TasksWorkflowTests test_pilot_studio_calendar_entry.CalendarEntryTests test_pilot_studio_calendar_task.CalendarTaskTests -q
$out=Join-Path $env:TEMP ('vance-task-calendar-browser-'+[guid]::NewGuid().ToString('N'))
.venv/Scripts/python.exe ops/test_voice_studio_task_calendar.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output $out
```

All six initial focused host cases passed (7.034 s), with actual disposable loopback Google Tasks identity/list/page verification and disposable Calendar exact provider readback. Verified same-title row identity, wrong row/digest refusal, partial page rejection, separate approved Calendar effect, tampered source refusal, revoked read after approval and duplicate suppression after a fresh source read. No real provider calls or spending. Browser result is recorded separately after actual Chrome execution.

Combined regression **23/23** passed (25.363 seconds). Final actual Chrome report: `vance-task-calendar-browser-af50298264c14bbb8a5d71690be53382/report.json` in local temp, 17 source/test assets pinned unchanged, strict verified owned browser closure, all three stages passed (5.483 seconds). Four screenshots show the positive selected task/title/due date and blank clocks, 390px mobile edit without horizontal overflow, exact separate Calendar review, and verified event. Actual disposable Tasks loopback provider made exactly five GETs for the identity/list/page read; no Tasks mutation or further Tasks requests during Calendar preparation/approval/dispatch. One independent verified Calendar fixture create, exact edited title/start/end, no attendees, no email and no real provider traffic/spend.
