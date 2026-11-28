# Repeat the last completed local conversation reply

In normal private-owner Studio, type or say **“say that again”** or
**“repeat that”** after a completed ordinary conversational reply. The same
exact wording can be presented again without calling the model, creating a
new assistant turn, changing work, or asking for approval. The current speech
toggle and voice settings still apply; text-only Studio visibly labels the
result “VANCE · repeated text.” A repeated spoken reply uses the existing
local renderer and stop controls.

This is a narrow session control, not a general model-answer lookup. A quoted
instruction, mixed work request, or request for arbitrary earlier conversation
remains outside the control. A request with no eligible completed source
receives an honest unavailable status rather than a guess at what was heard.
The explicit offline owner session supports the same normal conversation
control. Private Company, crew and carrier sessions are not eligible.

## Source and playback authority

- The ordinary successful no-action model-plan branch marks a candidate only
  when its guarded output is ordinary dialogue, rather than a work/revision,
  contact clarification, approval or receipt presentation. Deterministic
  controls, status/receipt replies, local reviews, pronunciation previews,
  failed-generation and context-reduced results cannot become replay sources.
  A host-attached foreground work presentation also disqualifies the reply.
- A source becomes eligible only after the original exact **complete played or
  displayed** acknowledgment commits. A fully displayed reply has `heard=0`;
  this does not mean physical hearing or reading occurred. A partial prefix,
  hidden/unacknowledged reply or cancelled generation is never eligible.
- The session retains only a RAM source pointer and fingerprint, and verifies
  the exact original complete assistant message, local turn, account/session,
  scope and generation before presenting it. There must be no newer owner
  message in the journal. No historical lookup, other channel's newer input,
  stale Company/private scope, epoch change or deleted source can substitute
  for the original. Reconnection has no pointer and cannot replay from the
  saved history. A normal new intake clears it; only completed-source
  next-input teardown can preserve the pointer until the exact control arrives.
- A repeat uses a new transport generation and the existing exact live
  source/media authorization, with no additional durable user/assistant
  turn, task, approval, model usage or provider request. A replay-specific
  monotonic range fence prevents duplicate/backward neural requests within
  the generation. Playback/display acknowledgments are transient completion
  only; they cannot create duplicate or falsely-heard history. Repeating
  again requires a new explicit request ID. Stop, interruption, mute or
  scope/source withdrawal retires the presentation and prevents late media
  or ACKs. Local audio that was already played cannot be retracted.

## Fixture evidence

Reproduce the focused source tests and deterministic UI contract:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
& .vance/activity-env/Scripts/python.exe -m unittest -v test_pilot_voice_repeat
node ops/test_voice_repeat_ui.mjs
```

The ignored draft overlay was explicitly imported before the runtime source
freeze lifted (10/10 focused tests, 6.949 s), followed by 32/32 actual source
tests (39.736 s) spanning the repeat, Telegram/Studio continuity, local speech,
streamed speech, pronunciation and authorized work-speech fixtures. The actual
authenticated loopback WebSocket test sends the completed text-display receipt,
then a distinct repeat request and exact text display, rejects a forged played
ACK in text mode, ignores a duplicate request ID, and exercises fake-WAV
buffered and synthetic PCM streaming media ranges. Duplicate buffered and
cross-transport range requests and stale post-Stop media requests returned
HTTP 409; a duplicate streaming range returned the fixed `speech-error`
stale category. The actual SQL turn/message/task/usage/activity snapshots
and fixture model call count remained unchanged by repetition. Separate cases
covered normal offline owner, partial/hidden source, approval prompts, private
scope, newer cross-channel input, erased source, epoch and reconnect. An
additional priority-mute/host-attached-work disqualification case passed, and
17 existing focused local-voice/offline history, action, interruption,
foreground progress, privacy and epoch cases passed (14.095 s). The final
extended actual media replay case passed independently (0.518 s). These are
50 distinct source tests, including 11 new focused cases; the extended media
case was rerun after adding the streaming/cross-transport assertions.

The current production JS controller blocks passed deterministic V8 execution
with minimal DOM/wire stubs: exact typed repeat teardown preserves only the
completed source, mixed/ordinary input retains its prior cancellation
behavior, repeated text uses the distinct label and exact Unicode display
length, and normal text presentation is unchanged. The local Node executable
was unavailable in the current shell; the same reusable test function ran in
available V8 with equivalent assertions. Ruff and mypy passed.

Local evidence files: `.vance/voice-repeat-source-tests-20261128.txt`,
`.vance/voice-repeat-regression-20261128.txt`,
`.vance/voice-repeat-priority-20261128.txt`,
`.vance/voice-repeat-stream-media-20261128.txt` and
`.vance/voice-repeat-ui-contract-20261128.json`. These are disposable source,
loopback, fake renderer and deterministic UI contract tests only. No real
Chromium render, installed microphone, real spoken-command recognition,
actual hearing, carrier conversation,
live provider, paid access or additional native model run is claimed.
