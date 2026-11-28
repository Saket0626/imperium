# Studio first-turn conversation starters

The previously empty Studio thread now provides a compact starter panel
using the existing warm paper palette, typography and interaction style.
The onboarding artwork, setup screens and media controls remain unchanged.
The panel is separate from the conversation's live log; it never pretends
that an example is a message from the assistant or a completed action.

In an authenticated, unmuted, idle first-turn session, three static examples
fill the editable composer when selected:

| Scope | Examples |
| --- | --- |
| Normal or offline assistant | Think it through; Draft a message (wording only); Make a reminder only when the host exposes local reminders, otherwise Check the time |
| Already-active private Company | Keep me company; Play a short game; Private session (bundled local privacy guide) |

The UI displays **examples**, not a claim that a model, external connection,
carrier or service is ready. Local model readiness is not part of this
normal-session ready projection; Company retains the existing truthful
readiness note. The example wording uses no real provider, contact, saved
memory, prior conversation or user-specific fact. The user can inspect,
edit or discard it, and Send is still the only normal submission path.

The panel requires the authenticated ready frame's exact current scope,
enabled owner/local profile, normal unmuted state and the real controller's
idle/open socket check. It is hidden when the room is hidden or backgrounded,
the composer contains text, a microphone or pending/transcript/media turn
is active, or the conversation/review/progress already contains content.
It cannot overwrite typed content, even through a retained stale button.
The first real submitted turn, host turn, scope change, human-priority
mute or session end retires it for that authenticated session and clears
the button DOM. A fresh authenticated Company or offline session may
display its own appropriate static examples. No examples are persisted.

## Verification

`ops/test_studio_first_turn_ui.mjs` passed all 11 deterministic production-JS
DOM gates: normal/offline/private projection, exact scope, editable-only
behavior, no auto-send, native keyboard button semantics, busy composer and
media/preview fences, retirement/stale clicks, separate live log and source
mobile/reduced-motion styles. Both full JavaScript files syntax-compiled
successfully in V8. This evidence is not a physical browser interaction.

An initial disposable actual Chromium run captured the normal authenticated
desktop and mobile/reduced-motion panel and passed its geometry checks,
then timed out on synthetic CDP mobile Enter activation. Its report and
screenshots remain in `.vance/studio-first-turn-20261128/`. The original
owned Windows browser job verified fully closed (active descendants zero,
root exit 0). The failed attempt did not record final key state, so no
post-key model/journal outcome is inferred from it.

The corrected fixture brought the desktop page to focus and delivered the
native Enter key with its text field before testing the mobile click. No
production UI change was needed for this recoverable fixture correction.
The actual retry passed:

- Authenticated normal session: three appropriate examples, native desktop
  Enter keydown on the card, card click, keyup on the now-focused composer.
  No form submit, zero model calls and unchanged SQL message/task/provider
  counts. Exact text was editable and the log remained empty.
- 390×844 mobile reduced-motion layout: all three cards fully within panel,
  no overflow, at least 44 px touch height, no transition duration. A card
  click only filled/focused the composer. Stale click could not erase
  unsent text. Clearing text restored the idle panel before the first turn.
- Explicit edited Send reached the local scripted model exactly once with
  the edited owner utterance, no review/action or external effects. Real
  context change retired the panel without reusing the blank thread.
- Fresh authenticated Company session had only Company examples. Priority
  mute retired them immediately, and a retained stale button could not
  fill the composer. No model call was caused by selection or mute.
- Offline session without local reminders showed the local-clock alternative;
  clicking it was editable only. Ending the session erased the panel,
  composer and live log.

No provider request or actual microphone, carrier, audible playback or
owner data was involved. Five screenshots and the actual report are in
`.vance/studio-first-turn-20261128-retry/`. The unique owned browser job
verified active descendants zero and root exit 0 after completion.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
# On a Node-enabled host:
node ops/test_studio_first_turn_ui.mjs
# Actual disposable local Chromium fixture; use a fresh private output path.
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_first_turn.py --output .vance/studio-first-turn-20261128-retry
```

The actual fixture uses a scripted local reasoning model to verify the
normal authenticated controller and journal, not to measure native model
quality, carrier delivery or human listening. No onboarding asset was
changed.
