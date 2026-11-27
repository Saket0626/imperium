# Keep text-only Studio conversations coherent

Previously the same text appeared on screen with speech disabled, but the next
question could not refer to it: only speech playback acknowledgments were
eligible for conversation history. Studio now distinguishes displayed text from
played sound. There is no change to the carrier playback contract.

- The host advertises `vance-reply-display-v1` alongside the existing presentation
  protocol. After presenting a text-only response, the browser waits for two
  rendering frames. It rechecks the current generation, presentation binding,
  connection, mute/priority controls, exact complete text and visible DOM. A
  hidden, replaced, interrupted or stale reply is not acknowledged. This
  protocol establishes the browser's display report, not that a human read it.
- The client reports the current generation, request binding and Unicode
  character count only. It never supplies the assistant words to the journal.
  The host stores its own exact action-free reply in the existing scoped history,
  under the normal session/account/epoch/privacy fence and a single writer
  transaction. `local_voice_turns.state='displayed'`, `heard=0`, `reply=NULL`.
  Duplicate, wrong-length, stale, speech-mode and closing-transport reports are
  ignored. If serialization fails, no text is buffered for later replay.
- This is not an approval receipt. Action-linked replies remain on their
  existing exact-review path; no new action state is eligible for approval.
  Recipient clarification and spoken work-status completion markers are not
  updated by display. Journal-derived context continues to use the existing
  freshness/redaction projection, not newly trusted facts. Ordinary owner
  history and offline/private recall retain their established scope rules.
- If playback is interrupted or fails, the browser does **not** silently
  reinterpret that as text-only display. Older clients with no display
  protocol are unchanged. No audio, carrier, external provider or inference
  service is needed for this contract.

## Evidence and reproduction

Native headless Chromium, real loopback WebSocket and disposable owner SQLite
journal, fixture reasoner. In one run, both complete visible text-only replies
were saved; a context-dependent follow-up succeeded by checking the reasoner's
actual prior assistant history. A genuinely hidden thread, a Stop event before
the rendering frame and a DOM replacement each left the generated reply out of
history. Exactly zero heard receipts, external actions, provider calls and
dollars spent. These are presentation and continuity checks, not human listening
or live handset evidence. The second Chrome run also presented one actual local
reminder proposal, retained its exact review controls, and left the schedule
unsaved. Report: `.vance/studio-text-display-browser-20261127-2/report.json`.

Eight focused tests additionally check normal rejoin, private isolation,
offline same-session visibility, journal-derived replies, wrong length and
request/generation, duplicate reports, partial speech, action linkage, writer
contention and transport invalidation.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_text_display
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_text_continuity.py --output .vance/NEW-text-continuity-browser
```
