# Exact displayed Gmail message → reviewed personal Calendar event

This is one connected conversational workflow, not email-driven automatic scheduling. It reuses the normal owner Studio, verified Gmail read, Calendar create validation, durable action journal and independent exact provider receipt.

## Ordinary owner use

1. Review and verify one exact Gmail message in normal connected Studio. Its deterministic receipt and exact reply address/subject must be positively displayed by the same current authenticated browser. No confirmation that the user heard or read the content is inferred. The source cannot be a multi-message result or unacknowledged voice reply.
2. Say or type “Create a calendar event from that email.” VANCE asks for the event's exact title, calendar date (including year), start time (explicit AM/PM or 24-hour clock), duration and IANA timezone. The same answer can be included in the initial request. For example, `Create a Calendar event from that email called "Project review" on 2026-12-03 at 3 PM for 30 minutes in America/Chicago`. A leading explicit title marker (`called`, `titled`, `call it`) also permits literal title without quotation marks. Neither the body nor the subject suggests any event detail automatically.
3. If answering the assistant’s question, the original question itself must be positively displayed or completely played, and the exact immediate prior message, focus and session must match. The wall-clock validator rejects ambiguous/nonexistent times, changed account zone, and past dates. Explicit first/second occurrence resolves repeated local times. Duration is real elapsed time; the final exact zoned start/end are displayed in review.
4. Approve the separate immutable `calendar.create` action. It creates one exact primary-calendar personal event, with empty attendees and `send_updates=none`. The sender is never an invitee by inference. There is no Gmail write, auto-send, available-slot assumption or model tool authority in this flow.
5. The existing Calendar provider executor persistently journals the outgoing write, uses deterministic identity and independent exact provider readback, and reports success only after verification. Duplicate identical event payload from the same source Gmail identity is refused even after a fresh read. Authorization and source proof are rechecked at approval and dispatch. Stale, changed, revoked, erased, private or wrong-session source is unavailable. Closing a session prevents uncommitted dispatch; corrections never silently replace a receipt-bound payload.

Gmail display proof now depends on Gmail read entitlement, not email send entitlement. The UI independently advertises reply and Calendar handoff only where each capability is currently available. Actual reply still requires both Gmail read and send permissions at proposal, approval and dispatch. No new provider credential or consent was requested; the existing local Google scope contract supplies these checks.

## Reproduce fixture evidence

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_gmail_calendar_event.GmailCalendarEventTests test_pilot_gmail_followup_reminder.GmailFollowupReminderTests test_pilot_gmail_reply_conversation.NaturalGmailReplyTests test_pilot_studio_gmail_reply.GmailReplyWorkflowTests test_pilot_studio_calendar_entry.CalendarEntryTests -q
```

Combined regression 57/57 passed (22.050s). Four additional current host cases—unquoted explicit title, ambiguous clock, wrong zone and session end after approval—passed; all 15 current focused host tests passed (7.546 seconds). The tests verify exact fixture Calendar state and no recipients, no duplicate effect even after a fresh verified Gmail read, stale/tampered proof rejection, scope revocation, missing display, no carrier/model action, and that read-only Gmail can support the context handoff but cannot send email. Browser evidence is separately recorded after actual authenticated Chromium execution, not inferred from the fixture tests.

Final actual browser run: `vance-gmail-calendar-browser-c9c38aa1a6d241a283e2b547a0046e84/report.json` under the local temporary folder. All three stages passed (3.7 s); 21 pinned source/test assets unchanged, strict owned Chrome closure, four screenshots including the 390px exact action review. Gmail send scope was absent: one verified Gmail read was positively displayed, exact details question was positively displayed, the literal owner answer produced the independently approved Calendar event, and the remote fixture state matched exactly. Zero writes before approval, one Calendar create plus independent GET, zero Gmail sends or invitations, zero model calls after the read, no real provider access and $0.

```powershell
$out=Join-Path $env:TEMP ('vance-gmail-calendar-browser-'+[guid]::NewGuid().ToString('N'))
.venv/Scripts/python.exe ops/test_voice_studio_gmail_calendar_event.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output $out
```
