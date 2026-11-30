# Natural Gmail follow-up reminder

After VANCE displays a completed, single verified Gmail message in the current normal connected Studio conversation, ask:

- “Remind me to reply to that email tomorrow at 3 PM.”
- “Remind me tomorrow at 3 PM to follow up on that message.”
- “Remind me to reply to that email on 2026-12-03 at 09:30.”
- “Remind me to reply to that email tomorrow.” VANCE asks only for the missing clock time. Answer “3 PM” immediately after the exact question is displayed (or fully played under the existing positive playback proof).

The whole-turn lane accepts explicit today/tomorrow or an exact ISO date, explicit AM/PM or 24-hour HH:MM, and explicit first/second occurrence for a clock that repeats when daylight-saving time changes. A missing day, missing clock, ambiguous bare hour, out-of-window or nonexistent time leads to a focused question, never a guessed schedule. One exact positively delivered clarification hop is supported; no endless implicit source carryover. If the answer still lacks the exact time, the owner must read the message again.

VANCE prepares the existing separate local reminder review with the actual owner-local ISO time/offset and literal selected message subject and reply address. This text is intentionally visible in the review so the owner can decline retention. Neither the body nor provider identifiers are copied into the reminder text. The owner approves the exact payload separately. Only then does the existing local reminder executor persist one independently verifiable visual-only schedule. No email is composed or sent, no text/call is scheduled, and the reminder will not automatically follow future Gmail changes.

## Exact source and authority

The initial path reuses the existing positively displayed complete single reply-eligible Gmail read proof (including the deterministic receipt-text digest and exact source/message/thread/anchor identity), which is valid for 15 minutes in the same normal authenticated session and conversation focus. This is not proof of physical hearing. Multi-message search, unconfirmed playback, other/old session, tampered source, intervening turn or disconnected/private/crew/offline context cannot supply this source. The existing read display offer is currently exposed only for the reply-eligible read contract; the reminder itself requires continuing Gmail read scope, not new send authority. No Gmail request occurs after the original approved read.

The optional clarification retains only immutable proof of the previous exact request/question; the original and subsequent literal timing are recomputed using their intake zone/time. Only an immediate exact owner time answer after full positive question display/playback may resolve it. Questions are decision-specific deterministic wording, not generated execution decisions. Mixed external instructions remain inert. Unknown/unconfirmed question presentation cannot fall through to the model to invent a source.

The selected source and exact reminder payload are recomputed at atomic proposal, approval and dispatch, including active scope, source age, current grant, future due time, exact identity and duplicate protection. Closing the owner session before the local commit prevents it; Stop speech alone does not cancel approved work. Material corrections retire only eligible genuinely pending work and demand fresh exact review. After successful verified local scheduling, the owner-approved literal local reminder remains independently manageable; this is not an external Gmail change or a hidden ongoing sync. Contextual request and source identifiers are not passed to a model as tool authority.

## Validation

- 15 focused actual owner-runtime cases: one-turn exact time, one-hop missing time/day, bare ambiguous hour preserving specified day, DST fold selection, no ACK/unconfirmed question, mixed literal instruction, tampered/revoked source, foreign session/carrier denial, intervening turn, Stop vs End, and duplicate after fresh read.
- Actual authenticated Chrome with disposable GoogleHTTP mailbox: approved one original read, observed positive exact Gmail receipt display, natural request with tomorrow missing only clock, received “What time tomorrow? For example, 3 PM. I won't send an email.” and verified the actual full displayed question, answered 3 PM, viewed separate exact mobile review (390 px; no overflow), approved, independently verified one local visual-only schedule with exact due instant. No post-read model calls, no additional provider read or send, zero genuine spend, strict owned Chrome closure and unchanged source pins.
- Reproduce in PowerShell from repository root: `$env:PYTHONPATH='prototype;prototype/tests;ops'`; `.venv/Scripts/python.exe -m unittest test_pilot_gmail_followup_reminder.GmailFollowupReminderTests test_pilot_gmail_reply_conversation.NaturalGmailReplyTests test_pilot_studio_gmail_reply.GmailReplyWorkflowTests test_pilot_studio_calendar_reminder.CalendarEventReminderTests -q`; `.venv/Scripts/python.exe ops/test_voice_studio_gmail_followup_reminder.py --chrome <Chrome executable> --output <new evidence directory>`.
- Evidence is fixture-only; it does not establish a genuine Gmail account operation, physical hearing, or handset delivery.
