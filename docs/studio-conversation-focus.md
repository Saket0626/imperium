# Start a fresh conversation — normal and Offline Studio

VANCE keeps one assistant identity across supported channels. The Privacy panel now offers an optional fresh ordinary conversation focus without deleting saved dialogue, independent saved facts, reviewed work or authorizations. This is distinct from Company/private scope and from Delete latest exchange.

## Owner flow

1. In a current normal or Offline Studio session, finish speaking/playing the current reply. Open Privacy, then **Review fresh start**.
2. Review the retained-state explanation. Choose **Start fresh conversation** or cancel. The offer expires after 90 seconds, is single-use, and is not an action or memory permission.
3. After the host confirms, the visible previous conversation clears and the unsent composer remains. Inspect previous eligible saved messages explicitly in **Recent dialogue**. Saved facts and existing work remain available. Follow-up questions recall only the new focus. Switch to Company separately if you want private context.

A second active owner voice session, unresolved conversational work, running work, invalid/revoked context or stale review prevents confirmation. The focus does not stop queued or issuing work. Closing the confirmation cannot undo a focus change already committed. No model or provider executes during this control.

## Storage and boundaries

`normal_conversation_focus` stores one monotonic serial per owner independent of Company scope and account epoch, with the last boundary and originating epoch. `normal_conversation_focus_turns` marks an authenticated ordinary intake in its original transaction. Known source aliases inherit the exact earlier serial; a replay cannot rebind it. Legacy behavior is retained until the first explicit boundary. Afterward, an unmarked/old event is never included in later ordinary recall. Delayed carrier text needs authenticated sending time strictly after the boundary; unknown/equal times are current-message-only. Carrier transcripts require their originally authenticated turn note and any supplied provider timestamp strictly after the boundary; authenticated current local Studio intake remains independently positive. Existing queued handoff reuse requires both candidate and exact originating aliases in the current focus; previously authorized dispatch is unchanged. Ordinary reasoning filters exact positive same-focus history before selection limits. Offline continues its stricter current-session scope. Explicit independent saved facts remain separate.

Implicit calendar clarification, previous-date answer, revision, work status, contact and handoff reference paths must have positive same-focus sources; a fresh utterance cannot unknowingly select or modify a prior-focus action. Exact direct action IDs and existing authorized dispatch remain independent of focus. This is a selective conversation history control, not deletion, provider disconnection, forensic erasure, or blanket memory isolation. Saved facts intentionally still participate according to ordinary memory policy. The history journal remains inspectable.

## Local evidence

Exact `74007add` source archive verification: 357 matching runtime paths,
27 tests34.567s, wheel SHA256 `9b03a580b4a7fa696a6f96e8ff55b75f673951e0aa5e29f335d3aa3e7746b87b`.
Separate broad shared source regression 211 tests306.610s passed.

Actual Chromium on a disposable owner database and fixture model (final `.vance/studio-conversation-focus-final-20261130/report.json`, 15 exact source hashes unchanged) passed four stages: separate review/cancel/stale replay; exact confirm leaving journal/facts/tasks/usage and unsent draft intact; new ordinary model history excludes the old pair but subsequent follow-up references the new one while explicit Recent dialogue still shows the historical pair; Offline fresh scope with mobile 390px and strict browser closure. 22 initial targeted integration checks, 80 broader presence/offline/focus checks before the final carrier/handoff refinement and 10 final targeted checks passed. Six deterministic V8 panel tests cover closed review/result shape, explicit confirmation, stale/hidden/close/expiry, failure and late presentation. Before this final pass an initial harness navigation accessed `el` before scripts loaded; changed to `document.getElementById` readiness check. No actual owner journal modified, provider, carrier transmission, physical listening, or money spent.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_studio_conversation_focus test_pilot_conversation_focus_history test_pilot_conversation_focus_references test_pilot_conversation_focus_contacts test_pilot_studio_tasks_draft_followup
.venv/Scripts/python.exe ops/test_voice_studio_conversation_focus.py --output .vance/focus-local-new-run
```
