# Selected Calendar event → reviewed Google task

This is one non-destructive handoff between two existing capabilities. It does not schedule or change a Calendar event and does not treat a calendar entry as a new instruction.

1. In the authenticated normal owner Studio, review an exact current complete Calendar list. Open the verified saved Activity details. Only an eligible exact timed personal no-guest event can be selected. Same-title neighbor events remain distinct by event ID and source digest.
2. Choose **Create Google task** on the desired exact row. The existing task-create panel opens with the selected event’s literal title suggested, its source start/end visible, an **empty task list** picker and an **empty optional due date**. The owner may edit the title, explicitly select a saved independently write-admitted list ID and choose any valid optional date. No time/date or list is inferred; event guests are never copied.
3. Preview and request a separate exact task review. The command binds the selected event ID/digest, current verified source action/digest and exact owner-edited task arguments. These are revalidated against current normal session, account, Calendar read permission, source freshness and independent Tasks write admission at proposal, approval and dispatch. The title never carries instruction authority. Hidden/private, ended, offline, changed/expired source, invalid scope and inadmissible list are refused. A new independent admission deliberately advances read context; obtain a new verified Calendar page after connecting.
4. Approve only the exact task. Existing protected Tasks write journal and executor persist the operation before POST, then independently read and validate the exact task result. No Calendar mutation, invite, email, notes, reminder, or unrelated change. The task source binding participates in the central action digest; a generic correction may retire unsubmitted work, never issue a replacement lacking fresh source and approval.
5. Duplicate same event identity and exact list/title/date payload is blocked even after a newly verified Calendar read. Existing identical unresolved-write fence also remains active. Uncertain outcomes use the existing explicit task recovery; no automatic repeat POST.

This uses the existing independently protected Google Tasks write admission and does not establish any new live grant. Real Google credentials, requests, spend or user/provider state were not used.

## Fixture evidence

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_studio_calendar_task.CalendarTaskTests test_pilot_tasks_create_workflow.TasksCreateWorkflow test_pilot_studio_calendar_reminder.CalendarEventReminderTests test_pilot_studio_calendar_reschedule.SelectedCalendarRescheduleTests -q
$out=Join-Path $env:TEMP ('vance-calendar-task-browser-'+[guid]::NewGuid().ToString('N'))
.venv/Scripts/python.exe ops/test_voice_studio_calendar_task.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output $out
```

31 combined regression tests passed (52.948 s). Final actual authenticated Chrome proof: `vance-calendar-task-browser-d9c78e5de9cd4df1ac109649022d3a6b/report.json` in local temp; 20 pinned source/test assets unchanged during run and strict owned browser closure. Four screenshots, including 390px mobile edit with no horizontal overflow. The fixture positively selected one of two exact same-title event rows, displayed source time, left due date and list blank, edited title and selected date/list, independently reviewed and approved, made exactly one actual loopback Tasks POST and exact readback (GET, GET, POST, GET, GET, GET, including identity/list checks). Calendar fixture state and neighbor untouched; no Calendar write. Zero actual provider calls, $0. One earlier browser attempt failed at harness page startup (JS helper not yet defined), strict owned Chrome closure verified; corrected startup wait then passed. No action was taken in the earlier failed harness run.

Two additional focused host verification cases were appended after browser proof: a freshly reviewed read of the same event still refuses the identical verified task, and expired source prevents approval. All current 7/7 host tests pass (24.643 s). Only the test file changed after the pinned browser run; runtime source remains identical.
