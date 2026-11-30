# Natural Gmail reply after a positively displayed read

## Owner experience

In normal authenticated Studio, ask VANCE to read a single Gmail message, then approve the exact read. Once the verified read result is rendered, the action card shows the deterministic verified email preview, exact reply recipient and original subject. As the immediate next owner turn, type:

> Reply to that email with: Yes, Tuesday works. Please confirm the day.

A complete literal quoted form is also accepted, e.g. `Could you reply to that email with "Yes, Tuesday works."`. The colon (or complete quote pair) separates the outgoing message from the request. Anything after the colon is the literal body to review, not additional assistant instructions. Reply-all, plural references, missing text, or extra instructions outside a quote are not treated as authorized send commands. Multi-message search results never supply an implicit reply target. This is a narrow deterministic continuation, not arbitrary natural-language recipient inference.

The exact recipient, original subject, message ID and owner-supplied body appear in a new separate Gmail review. The same existing review/dispatch/MIME-verification path owns the write; VANCE has not sent anything until the owner separately approves. To revise a pending approved draft, explicitly correct/cancel it, then use the original verified message in Activity → Reply to this email to edit and create a fresh exact review. A new conversation focus does not cancel independently approved work.

## Delivery and proof

The prior Gmail read is a verified Action Review result, not a played utterance. Only the actual rendered verified email-preview and exact reply-target card in the active normal browser receives a display acknowledgment, after two rendering frames and an exact DOM field/binding/visibility check. The host rechecks current session, account, generation, scope, focus, grant and exact verified receipt, then independently reproduces the deterministic receipt text before journaling a single hash-only activity acknowledgment that pins both source and displayed receipt. The browser checks the complete literal preview and recipient/subject DOM fields before its acknowledgment. This proves presentation, not that a human read or heard the result. There is no inferred audio delivery, no background or carrier ACK, and no replay from previous sessions or Company/private contexts.

The natural source proof reconstructs the immediate prior owner request, its one verified Gmail read, exact source digest, positive display before the follow-up intake, and matching historical conversation focus serial. No intervening ordinary owner/assistant events, stale or changed receipt, multi-message result, or unacknowledged read can authorize a reply. The resulting approved review remains independently actionable within its exact source freshness and grant boundaries; resetting conversational recall afterward is not work cancellation. Exact source identity is hashed, and provider-side pre-submit and post-submit MIME/thread verification and duplicate/unknown-outcome fences are unchanged.

## Evidence

Actual authenticated Chrome fixture: `build/gmail-natural-chrome-20261130-final/report.json`. The browser approved an actual fixture Gmail read, received and rendered the verified single-source response, saved the exact DOM delivery acknowledgment, typed the natural follow-up, reviewed the exact payload, and separately approved one synthetic send. The independent fixture mailbox matched exact recipient, subject, body, thread, In-Reply-To and References. Browser source pins remained unchanged during the run; browser closed. No real Google reads/writes, provider spend or physical audio. Two earlier authenticated Chrome runs also passed before the final guard and visual refinements. The last refinement moved the actual verified email preview into the reply-target card and pins its exact deterministic text.

Fourteen focused tests cover missing/forged/repeated ACK, other session/carrier, stale/tampered read, intervening owner turn, fresh context, separate approval surviving focus reset, exact quoted vs command body, multimessage search and reply-all/plural refusal, duplicate after new verified read, tampered deterministic email preview, and a complete exact reviewed send. All passed. Before the final receipt-text refinement, the 35-test combined Gmail, Calendar-offer correction and conversation-focus regression passed (127.471 s). Actual microphone-transcribed follow-up remains unmeasured; the browser may accept the same exact confirmed transcript grammar if the prior source was positively displayed.

Reproduction:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest test_pilot_gmail_reply_conversation.NaturalGmailReplyTests -v
.venv\Scripts\python.exe ops/test_voice_studio_gmail_reply_conversation.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output build/gmail-natural-chrome-new
```
