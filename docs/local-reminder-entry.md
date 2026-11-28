# Exact local reminder entry

The authenticated owner Studio now has a **New reminder** control in Reminders. This is an alternative to asking VANCE conversationally to create a reminder. The ordinary language/model path remains unchanged. The control is available in normal owner Studio and the explicitly started Offline Owner session, not Company, crew, private, muted or ended sessions.

Choose a date and local time, and type the exact reminder text. **Check time** resolves the saved IANA time zone on the host without submitting the text, creating an action or scheduling anything. A skipped daylight-saving hour is rejected; a repeated hour requires the owner to select its first or second occurrence, with the two UTC offsets and UTC times visibly distinguished. The preview shows the precise local date, time, offset, zone, UTC instant and literal reminder text. The native browser time picker may display AM/PM depending on locale; the exact preview uses 24-hour notation.

**Request exact review** explicitly submits a visible owner-attributed local chat turn. It does not overwrite an existing unsent composer draft. The exact closed command is:

```
Create local reminder at 2026-11-01T01:30:00-06:00 in America/Chicago with exact text "Read the workshop notes"
```

The host validates the exact command, current owner/session/account epoch, current time zone, admissible future instant and literal text. It enters the existing local proposal/review/executor path without a model call. The user must still approve the standard exact review. A time check, form preview or dismissed review creates no schedule. The original local reminder quiet-hours, cancellation, notification and acknowledgment policies remain in force; this does not create a carrier alarm or a Google/other provider event. Input/preview is retired on scope/turn changes, hidden tab, Stop, mute and session end; stale time-check responses are rejected. The normal local reminder limits and current permissions have not changed.

## Verification

Source fixtures: `prototype/tests/test_pilot_studio_reminder_entry.py` passed 8/8 (0.78 s), including both Chicago folds, nonexistent time, malformed/past/out-of-range values, literal quoted and multiline content, current scope/epoch/time-zone fences, exact owner proposal/review/verified local receipt in normal and offline mode, private refusal and unaffected conversational routing. The deterministic DOM/wire fixture `ops/test_studio_reminder_entry_ui.mjs` passed nine cases; the existing snooze UI fixture also passed with its test-only new empty control state. The combined reminder/local voice/offline owner suite passed 73/73 in 30.346 s.

Actual Chromium: `ops/test_voice_studio_reminder_entry.py --chrome <installed Chrome executable> --output .vance/studio-reminder-entry-browser-20261128-quiet-policy` passed all six stages in 4.704 s. The report and screenshots are local ignored synthetic evidence, not owner records. It exercised:

- Nonexistent time and explicit repeated-hour choice without creating a task.
- An actual owner-attributed turn, exact standard review and separate approval; selected second occurrence `2026-11-01T01:30:00-06:00` (`07:30 UTC`) and verified local schedule.
- Quiet-hours hold across rejoin, followed by due notification and existing acknowledgment after quiet hours cleared.
- Private mode retirement and rejection of a late time frame.
- Explicitly credential-free Offline Owner rejoin and a second verified local-only reminder.
- Existing unsent draft preserved, no overflow at 390 px, and confirmed owned Chromium closure: Windows child job active 11 to 0, root exited 0, browser close acknowledged, no forced termination.

The final report records two verified synthetic local schedules, zero model calls, zero provider calls, zero carrier tasks and $0 spend. Visual QA inspected `reminder-fold-options-desktop.png`, `reminder-exact-time-mobile.png` and `reminder-standard-review-before-approval.png` in the final output directory. This is authenticated browser/host/journal evidence, not a live handset, operating-system background notification or real owner reminder test.

## Preserved fixture failures and corrections

Earlier runs remain under `.vance/`, with sanitized `failure.json` records. No production expiration, authorization, quiet-hours or dispatch checks were relaxed to obtain the final pass.

| Output suffix | Failure and correction |
| --- | --- |
| `20261128` | Fixture queried reminder schema before host initialization; explicitly initialize the disposable fixture. No browser launched. |
| `20261128-retry` | Fixture requested a 7,200-second room, exceeding the 1,800-second production bound. Used bounded rooms and rejoin after synthetic clock advancement. Owned browser job closed 11 to 0. |
| `20261128-final` | Time selection/mobile/draft stage passed; review wait timed out. Diagnosis: synthetic host clock in early November compared against browser's real November 28 clock in the existing review expiry check; the failed run did not capture every intermediate review field. The next fixture aligned browser `Date.now` with the controlled Store clock via CDP, without bypassing expiry. |
| `20261128-clock-aligned` | Actual first schedule and verified receipt passed; fixture incorrectly expected `due` during all-day quiet hours. Existing tick correctly leaves reminder `scheduled` and hidden until contact policy permits. Corrected assertion, then checked due transition and acknowledgment when quiet hours were removed. Owned browser job closed 11 to 0. |

The final passing run is `20261128-quiet-policy`. The sole remaining relevant delivery boundary is the same as existing local reminders: this is a local Studio control and durable local schedule, not a promise of handset delivery or operation when the host is off.
