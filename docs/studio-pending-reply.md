# Calm, exact pending reply controls in Studio

Local reasoning can take several seconds (observed native warm turns often take roughly 15–18 seconds). Previously the conversation showed a small session-header status while the center chat/composer area did not show a local reply wait; the nearby **Stop speaking** control could be ambiguous while no audio had started.

Studio now uses a compact, static pending band immediately below the conversation and before the composer, **outside** the conversation log. It displays only the actual local foreground request lifecycle:

- **Waiting for the session…** after the explicit current typed send.
- **Preparing a reply…** after the exact matching host turn frame; also used for an accepted recognized-voice turn.
- **Still waiting for a reply…** only after the existing matched host reply-progress frame (the host emits it after a real wait).
- **Checking saved status…** only for the existing exact matched saved-status preparation frame.

There is no simulated typing, percentage, countdown, animated progress, fake assistant message, spoken acknowledgement, model call, tool execution or new work authority. The existing session header is still the accessible live status. The band is not a transcript, copy/export target, playback receipt or heard-speech record. A real reply is rendered only by the existing foreground response path.

**Stop reply** uses the existing exact current interruption/cancel-reply transport. This stops the waiting conversational response; it does not claim to cancel already queued or externally issuing work. **Correct message** uses the same retirement, then focuses the normal editable composer. For a typed request, the exact current submitted text may be restored only into an empty composer; an existing draft is never overwritten. For a voice turn, focus is offered without inventing/restoring an unconfirmed transcript. Nothing is automatically submitted. Escape stops the current reply only when handled by the composer or pending band (not globally); IME composition and key repeats are ignored. The controls remain at least 44px high and need no animation.

The pending object binds the exact current request ID, Company scope and accepted generation. Later frames cannot revive a stopped or superseded request. A reply, error, interruption, priority/mute, hidden document, scope transition or session end clears the panel and its optional current typed draft copy. A separate RAM-only retired request ID also fences delayed host turn acceptance after a hidden/privacy retirement, even if the underlying request is still running. This retires only the presentation, not the underlying work; a fresh explicit typed or recognized-voice request can still show the band. The original draft copy is held only transiently in browser RAM for this same pending request; no new durable storage or model context is introduced.

## Verification

`ops/test_studio_pending_reply_ui.mjs` executes the actual production controller functions in an isolated deterministic DOM: exact immediate/accepted/host-progress/status states; wrong request or generation refused; no synthetic timer or work API; typed correction restore with no auto-send, unsent draft preservation, no voice transcription invention, scoped Escape and IME/repeat protection, stale/mute/hidden/ended/scope/superseded fences. The existing reply-copy source harness (28 cases), repeat transport/display and 15 microphone-recovery cases also pass. Copy visibility assertion now inspects the bounded actual hidden-document handler; it still requires copy retirement and checks transient/pending retirement when each feature is actually present. No clipboard or microphone hardware claim follows from these source tests.

A separate actual Chromium fixture uses deliberately held **disposable model responses**, not native inference or a real provider. First run `.vance/studio-pending-reply-browser-20261128/report.json` passed all five stages (5.15 seconds wall): actual host two-second progress, Correct restores the exact current typed text to the empty editable composer without another Send, scoped Escape stops while preserving an unsent draft, mobile Stop retires the same response, and only the fourth real reply appears after three held/cancelled replies are released. No ghost assistant entry or cancelled response in SQL, no action/SMS task, no provider request, $0 spend. The desktop and 390px screenshots were visually inspected; controls remain readable and no horizontal overflow. The exact owned Windows Chrome job verified active processes 11→0, root wait/exit zero (body completed). After adding the retired-request fence and deterministic hidden-to-visible delayed ACK/private-scope/fresh-voice holdouts, the full final actual fixture `.vance/studio-pending-reply-browser-20261128-retired-fence/report.json` passed all five stages again (4.42 seconds wall), exact owned Windows job active 19→0, root wait/exit zero. This is fixture UI/authority evidence, not a native model latency improvement or physical voice test.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/test_voice_studio_pending_reply.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/<new-pending-reply-browser-run>
```

The new presentation does not improve native model inference latency by itself and does not make a delivery, external work, or medical/mission assurance. It makes the existing wait and actual owner controls visible without inventing progress.
