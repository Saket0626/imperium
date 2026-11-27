# Keep VANCE's voice consistent while work finishes

Studio's optional spoken work updates previously always used the installed
system voice even when ordinary English conversation used the selected local
Pocket expressive voice. The same selected compatible expressive voice can
now narrate a current foreground progress notice or verified/uncertain saved
result. The existing **Speak work updates** opt-in remains required. Text
activity remains authoritative. This introduces no provider, model call,
approval, task-state transition, or external effect.

## Separate work-media contract

- Legacy browsers and unsupported language/accent choices retain the
  existing installed-voice path. A new client negotiates
  `vance-work-speech-media-v1` alongside foreground work capability.
- The normal `prepare-work-playback`/`prepare-work-result` handshake first
  rechecks the current exact task and lease/receipt. Only a fresh bounded
  message (≤180 original characters) gets a random one-use transient media
  grant. Longer messages stay on the existing installed-voice/text path;
  neither long-text truncation nor a second model paraphrase is introduced.
- The separate work grant binds current session, generation, request,
  action, exact host-owned message and work kind/proof. The media-only
  WebSocket or buffered HTTP receives the ordinary speech key plus the work
  token and exact whole range, never client text. A partial range, replay,
  wrong token, stale session, lease or receipt produces no work audio.
- Media admission is bounded to 1.5 seconds from the fresh host grant, with
  a 25-second maximum work-media lifetime. During synthesis and streaming
  drain, the host rechecks the current scope and exact running lease/message
  or terminal result proof. Media-only journal reads give a brief writer
  collision one bounded retry (up to 50 ms total); they do not reuse old
  proof or advance new audio while it is unavailable. An invalid or lost
  proof retires the grant and cannot be resurrected. Ordinary foreground
  polling stays no-wait. Buffered speech rechecks before returning audio;
  the existing live work-withdrawal feed stops it if the saved state changes
  during playback. Neither route sets primary reply state, heard counts, or
  completion/approval acknowledgments.
- The browser maintains a separate work audio owner, honors the existing
  no-overlap/watch gating, and stops it immediately on priority mute, new
  input, confirmed interruption, opt-out, Stop or superseding work result.
  Stock previews cannot overlap active work audio. A current renderer that
  is unavailable before receiving any audio may fall back to the exact
  installed-voice message; stale, busy or partial media never re-speaks it.
  Normal speed can stream PCM; explicit non-default speed uses buffered
  playback. No literal pronunciation aliases are applied to work receipts.

Stop is still **not** cancellation of an external operation. Work execution,
provider verification, review, journal facts and channel authority stay
independent of speech. Work speech being generated, buffered or played does
not establish a particular human heard it.

## Local reminder result

The first native replay exposed a separate omission: the in-app review
correctly saved the local reminder, but no foreground result was offered
because the connector receipt formatter expected an external-style retrieval
timestamp. Local reminders now have a narrow read-only foreground projection.
It requires the current reviewed task, verified exact schedule receipt and
matching active scheduled row/digest/epoch, confirms the original action
time, future due time and local-visual-only policy, and uses the existing
deterministic schedule wording. It explicitly says no text or call is
scheduled. Receipt tampering, due-time mismatch or cancellation withdraws
the result. This does not add an external schedule or change execution.

## Actual local result and verification

The final native replay used one pinned Pocket process, the verified alternate
**Alba** stock asset, actual muted Chromium, disposable SQLite and fixture
reasoning. The Calendar running/verified state is a synthetic journal fixture;
the reminder was a real exact in-app-reviewed local schedule, not a provider
or owner schedule. Primary replies and the exact work words reached the same
Alba renderer.

| Evidence | First PCM from renderer | Browser work start event |
|---|---:|---:|
| Calendar running notice | 101.4 ms | 155.8 ms |
| Calendar saved-result fixture | 137.8 ms | 188.7 ms |
| Reviewed local reminder result | 115.2 ms | 156.4 ms |

The running notice was active when the saved result superseded it. The
Calendar result and reminder both completed their renderer stream and actual
browser worklet drain; the reminder produced 204,480 valid 24-kHz samples,
with 395 current proof reads and no busy or empty proof. Opting out while
speech was running stopped playback and suppressed later result audio. Stop
retired the notice without changing the running task. All cases retained the
primary assistant history unchanged. Exactly one approved local schedule was
saved, with the intended text, due time and verified task linkage.

The preceding native reminder run (`studio-work-stock-20261127-2`) reported
an incomplete renderer, despite the correct saved schedule. No completion was
accepted. The current-delivery and work proof reads were then consolidated
into one snapshot with bounded fresh busy retry, and the final fixture was
strengthened to require renderer and actual worklet completion independently.
The earlier failure's exact cause is not proven; the final run completed with
the stronger gate. These are local render/browser events, not first intelligible
audio, comfort ratings, external Calendar verification or physical hearing.
Report and screenshots: `.vance/studio-work-stock-20261127-3/`.

Twenty-five focused Python tests passed, covering one-use grants, exact
work-media wire, busy proof recheck, stale lease/result/retired primary,
local reminder verification/tamper/cancel, Studio review and the existing
stream contract. Both deterministic browser and speech-stream contract
suites passed. No actual provider calls, inference execution, real listener
audio or spending.

Subsequent integrated source regression covered 195 successful tests and
two isolated supplemental authorization/ownership cases. The frozen wheel
contained 211 matching runtime files; 52 distinct targeted tests passed
across two invocations, including exact work media, reviewed reminders,
Studio, display and pronunciation. The first command mistyped two module
names (loader errors only); the corrected invocation passed all 20 tests.
Both archived Node suites passed.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
& .vance/activity-env/Scripts/python.exe -m unittest -q test_pilot_work_speech_grant test_pilot_work_speech_media test_pilot_studio_reminders test_pilot_local_speech_stream test_pilot_studio_workflow
& .vance/activity-env/Scripts/python.exe ops/test_voice_studio_work_speech.py --output .vance/NEW-work-stock-browser
node ops/test_voice_lab.mjs
node ops/test_speech_stream.mjs
```
