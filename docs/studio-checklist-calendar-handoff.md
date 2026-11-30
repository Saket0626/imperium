# Local checklist to separately reviewed Calendar event

## Owner workflow

In normal connected Studio, open **Activity → Local checklist → Open local checklist**. Select **Prepare Calendar event** on a current open checklist item whose exact title fits the existing Calendar title contract. VANCE verifies the exact selected item and the connected Calendar grant before opening a separate editable Calendar event draft.

The selected literal title and optional owner planning date fill the form. If a date exists, it is copied to both the start and end date fields; both local clocks remain blank. An undated item leaves all date and time fields blank. VANCE does not choose a duration, free slot, timezone conversion, attendee, invitation, or notification. You may edit the title and either date, then choose both local wall clocks in the displayed saved owner IANA timezone. **Check times** retains the existing exact host wall-time, DST fold/gap and duration checks. **Request exact review** submits the existing ordinary Calendar form, preserving a nonempty chat composer rather than overwriting it. The separate exact action approval and durable provider verification remain mandatory.

The checklist item remains independent: no completion, deletion or automatic change happens when preparing, reviewing or approving the Calendar event, and later checklist edits do not change or cancel an existing Calendar event. A completed item, an incompatible title (e.g. longer than 200 characters), a stale/mismatched item revision, revoked grant, private/Offline/peer context or stale generation/scope cannot prepare this connected draft. An already-open Calendar form is not replaced.

## Implementation boundary

The browser sends only the selected current checklist item ID/digest and current scope/generation with one correlation request. The host independently reads through the existing owner-local checklist browse/eligibility contract, selects the exact still-open item with constant-time digest comparison, checks the Calendar scope and normal Studio grant, and returns the literal bounded title/date/timezone. There is **no provider request, model call, checklist mutation, or action proposal** for this handoff. The response must match every displayed source field and the same current eligible browser session; late, detached, refreshed or changed rows cannot open a draft. Scope/visibility/generation retirement clears the existing Calendar form. The handoff is not an authority to submit the copied information; the explicit edited Calendar form is independently reviewed and revalidated at dispatch.

The operation is the existing personal primary Google Calendar creation: no attendee, send updates disabled, one stable reviewed operation, independent provider readback before saying verified. There is no new external execution path or duplicate scheduling logic.

## Verification

- Five focused actual-runtime tests pass: exact dated/undated source, stale/changed digest, wrong scope/generation/unknown item, completed/incompatible title, revoked/peer/Offline context, blank times refusal, explicit edited exact owner review and one independently verified fixture Calendar event, no checklist modification.
- Existing standalone production-source test suites: 11 Calendar-entry and 14 local-checklist groups passed in the V8 runner (25 total), including exact prefill date-only/no inferred clock, no active draft overwrite, invalid date/title, revoked/late/stale/mismatched source and detached button refusal.
- Actual isolated authenticated Chrome: `.vance/studio-checklist-calendar-20261202-b/report.json`. Four screenshots: selected current checklist source, blank clocks/date-only form, exact mobile time preview, separate owner review, and verified fixture Calendar result. The fixture first deliberately changes a displayed checklist row before clicking; the host refuses. Dated and undated sources then open the expected exact editable forms, an unsent chat draft stays intact, the owner edits title/date/time, and one independently reviewed synthetic Calendar event is created and verified by provider GET. No local checklist change, model call, real provider access, spend, or physical hearing. Browser source pins unchanged during run and owned browser verified closed. Initial browser fixture attempted the helper before the page loaded; the readiness check was corrected and the final full run passed.

Reproduce:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_studio_checklist_calendar_handoff.ChecklistCalendarHandoffTests
.venv\Scripts\python.exe ops/test_voice_studio_checklist_calendar.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/studio-checklist-calendar-NEW
```
