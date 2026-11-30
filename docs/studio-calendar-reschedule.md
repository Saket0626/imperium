# Reschedule an exact selected Calendar event

## Owner workflow

In normal connected Studio, run **Plan my day today** (or another explicit Calendar list request) and independently approve the exact Calendar read. Open that verified Calendar list receipt in **Activity → View details**. Current eligible personal events appear with the original title and exact start/end times. Select **Reschedule this event** on the intended row. Same-name events remain distinct; there is no title matching, inferred recipient, or automatic selection.

Only a confirmed, timed, nonrecurring event from the primary Calendar that is organized by the connected owner, not locked, of default event type, with no guest/omitted-attendee ambiguity is eligible. A complete current page from the same normal local Studio session is required. Shared, attendee-bearing, other-organizer, recurring, all-day, nondefault, locked or unverifiable events are deliberately outside this time-only lane. The selection expires 15 minutes after retrieval and may be narrowed with another exact Calendar read.

The existing Calendar form opens the selected title read-only and shows the old exact time range. Start/end dates are prefilled from those exact original boundaries in the owner zone, but **both clocks stay blank**. Choose new dates/times, including any separately selected DST fold. No duration or free slot is inferred. **Check times** is a local calculation; **Request exact review** creates the ordinary owner form request and preserves an unrelated unsent chat draft. A no-op exact time pair is refused. A separate review shows the exact existing primary calendar, event ID, ETag, fixed title, new times, timezone, empty attendees and no send updates. Nothing is changed until the separate approval.

## Source and dispatch contract

The provider list projection publishes a minimal eligibility digest of the actual eligible personal event identity/ETag/title/exact original times rather than new recurrence or guest metadata. The local source contract reconstructs the current exact verified reviewed list receipt, owner account/session and selected event hash; the exact new time form and saved source proof are independently checked at proposal, approval and dispatch. The form cannot add/change title, identity, guest list, or instructions. Old observations, partial coverage, private/foreign session, wrong scope or digest, revoked grant and no-op times are refused.

Pending or uncertain updates on the same event block another review; another independently approved update is not implicitly cancelled. A material correction to the selected pending update can cancel only a genuinely pre-dispatch operation, requiring a fresh exact source review; existing or uncertain effects are reported without creating a generic replacement. The existing durable operation journal and independent conditional Calendar update connector remain authoritative. Before mutation, a fresh exact GET must confirm current ETag, unchanged selected source identity and eligible no-guest personal event. The existing conditional PATCH uses If-Match, no send updates, no attendee or description payload; independent GET validates the exact selected updated event and continued eligible shape. Unrelated private operation metadata is preserved. Unknown/uncertain effects do not replay, and explicit recovery validates the same post-write eligibility.

## Verification

- Eleven focused actual runtime fixtures passed: exact eligible IDs including same-name event, rejected other-organizer/guest/recurring/nondefault/locked/all-day/omitted-attendee events, forged/wrong scope/session/partial/tampered/stale source, no-op, independent earlier approval conflict, revoked grant, changed ETag and changed guests even at the same ETag, raw carrier form refusal, material correction, exact conditional one-update and independent GET, and post-write ineligible readback remaining uncertain without retry.
- Actual isolated authenticated Chrome: `.vance/studio-calendar-reschedule-20261202-a/report.json`. Five screenshots, including 390px mobile exact time preview. The browser reviewed the primary Calendar list, displayed two same-name eligible rows, selected one exact old time, declined a no-op, preserved the unsent chat composer, and displayed a separately approved exact update. Fixture mailbox/calendar state confirms one conditional PATCH plus independent readback, unchanged title/description/unrelated private fields, unchanged same-name neighbor and guest event, no attendee payload or notification, zero model calls, zero live provider access and spend. Strict owned browser closure and source hashes unchanged during the run.
- Physical speech and actual personal-account provider semantics are not implied by these fixture results.

Reproduce:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_studio_calendar_reschedule.SelectedCalendarRescheduleTests -v
.venv\Scripts\python.exe ops/test_voice_studio_calendar_reschedule.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/studio-calendar-reschedule-NEW
```
