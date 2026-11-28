# Optional brief spoken reply wait — isolated experiment

The actual local owner Vulkan measurement still has multi-second model
generation latency. The existing real host progress at two seconds and
[pending reply controls](studio-pending-reply.md) are honest visual
status; they are not primary speech or work completion. Existing work
speech is bound to a saved task/result after a proposal and cannot be
reused as a pending ordinary reply. This experiment adds no new model
call, speculative primary prose, execution/approval authority or fake
receipt. It aims to reduce uncertainty while the actual model is busy,
not reduce inference duration.

## Predeclared narrow initial scope

- Session-only opt-in, initially off. Ordinary provider-free offline
  owner Studio only, known selected English Pocket stock voice, actual
  recognized or exact reviewed speech input (host capture binding,
  not a typed or edited transcript). No Company/private/crew/carrier,
  work/control/compound send, local reminder or external action schema.
- The marker brackets the actual empty-action ordinary model call, not
  just queue time or a generic pending turn. It is session RAM only.
  A distinct one-shot offer is allowed only after ≥2 seconds of the
  actual current model call and exact generation/request/scope, subject
  to current normal owner/quiet/preferred voice policy. No timer claims
  that work started or completed. Existing broad visual progress stays.
- The spoken phrase is exactly the existing honest host status: “I'm
  still working on your reply.” On explicit enable **while idle**, the
  authenticated local media endpoint may prepare this single fixed
  literal with the currently selected stock renderer. No arbitrary
  text, conversation request, provider or model authority enters the
  media path. The browser keeps only the bounded public status clip in
  session RAM. Synthesis must not begin during the waiting model call.
- The host offer alone does not play anything. The browser additionally
  requires exact cached selected voice/current scope/request/generation,
  speech enabled, visible normal session, no priority/mute, and no live
  microphone/watch/capture. This first slice deliberately abstains while
  the live mic could hear its own acknowledgment; simultaneous listening
  needs separate held-out echo/interruption evidence. Existing explicit
  Stop or a new typed/spoken turn can retire it immediately. The primary
  reply always cancels the status before primary playback. No status
  entry in conversation, heard-prefix/playback/display ACK, approval,
  memory or journal. Cache/in-flight media retired on disable, voice or
  locale change, private/mute/hidden/End. A failed or blocked audio
  preparation/playback leaves the honest visual status only.

## Evidence plan

Isolated pure tests: one active marker, exact same request/generation/
scope, true 2-second elapsed wait, at most one offer, no stale result or
late old finally clearing a new marker, actual model-call context bracket
even on failure, quiet/preferred channel and strict nonempty bounded
24k mono signed WAV proof. The new helper grants no authority and is
independent of provider/work state. Five focused pure tests passed.

Actual disposable browser/held-model fixture after host integration:
synthetic recognized speech origin, explicitly prepare exact known status
clip while idle, actual 2-second held model then one playback with
nonzero rendered browser signal evidence, no status in transcript/ACK or
task. Release model while the status is audible and require immediate
status retirement and primary reply only. Stop/late reply, typed and
edited speech, short actual model, work/Company/quiet, opt-out/failure,
voice/cache change, live microphone/watch, and End are distinct negative
or cancellation controls. Use synthetic captured/audio content and no
physical microphone, user listener or native model during the fixture.
Renderer/recognizer fixture evidence is not real expressive voice
quality. Report actual offer/signal/stop timings, not claim faster model
response or acoustic hearing. No spend or external provider.

## Implementation and observed outcome

The Voice panel now offers **Speak brief waiting updates** only on the
eligible offline owner Studio protocol. It remains off on every new
session. Explicit enable prepares the fixed local phrase and reports Ready
only after the current idle authenticated clip is received. An expired,
incompatible or unavailable clip remains off; ordinary visible status is
unaffected. There is no extra model call and no use of the status as
conversation memory, playback-prefix evidence or action authority.

Run the focused source and actual disposable browser checks:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_reply_wait test_pilot_offline_owner
.venv/Scripts/python.exe -u ops/test_voice_studio_spoken_wait.py --out .vance/studio-spoken-wait-new-run
node ops/test_studio_spoken_wait_ui.mjs
```

Six focused source tests passed, including a real offline session with
an actual held reasoner invocation, empty action schema and zero
journaled status text. The legacy offline-owner suite passed 11 tests.
The deterministic exact production JS helper contract passed in V8
(Node unavailable on this host): current generation/request/scope,
one-shot status, private/company/hidden/priority/mute/watch/speed/voice
fences and explicit retirement.

Actual disposable Chrome report:
`.vance/studio-spoken-wait-20261128-3/report.json`. All 12 recorded
gates passed: default off; exact authenticated idle clip; genuine held
reasoner one-shot playback and primary reply retirement; explicit Stop
and stale reply suppression; no audio for typed or edited transcripts;
no audio for short model turns, live microphone/watch, all-day quiet,
or opt-out; one render prepared before the model and no supplementary
model call, task, schedule, transcript or provider request. There were
eight held/quick invocations of the fixture reasoner and two actual
status audio plays. Browser analyser detected nonzero signal 16.4 ms
after the first exact host offer; Stop click to the second player's
pause invocation was 0.4 ms. Browser was muted and the signal was a
synthetic tone, not native intelligible speech. These measurements do
not imply acoustic hearing, improved inference time, human comfort or
native Pocket availability. Exact Windows owned Chrome job closed
12 active processes to zero, root exit 0; no native sidecar launched.

Preserved early evidence: `studio-spoken-wait-20261128` failed before
Chrome because a new fixture account did not yet have a saved
communication object; `studio-spoken-wait-20261128-2` passed default-off
and fixed idle-media gates, then timed out on a test predicate that
returned a MediaStream instead of a boolean (CDP serialized it as an
empty object). The latter Chrome job also verified strict 12-to-0
closure. Normalizing fixture preferences and coercing that predicate
to a boolean fixed these fixture defects without changing runtime
behavior. The final full fixture and screenshot preserve positive
evidence separately. Native selected-voice listening quality, live
microphone simultaneous acknowledgment and carrier voice are not
verified and are not enabled by this optional initial experiment.

## Native stock phrase follow-up

The existing pinned float32 Pocket renderer was exercised separately with
the exact status literal and all four installed, hash-verified English
stock embeddings. The probe calls the same selected-stock
`PocketSpeech.render` used by the authenticated idle media route and the
same `valid_wav` gate. Each clip was held only in RAM; WAV/PCM hashes,
sample counts, transport-frame parity, rates, peaks and timings were
recorded. The native renderer and public loopback stock bank both closed
before the local Vosk recognition screen loaded.

| Stock voice | First PCM (ms) | Complete WAV (ms) | Audio duration (s) | PCM samples | Vosk word errors (6 expected) |
| --- | ---: | ---: | ---: | ---: | ---: |
| George | 125.2 | 686.2 | 2.04 | 48,960 | 0 |
| Alba | 168.4 | 706.1 | 2.04 | 48,960 | 0 |
| Anna | 174.3 | 758.5 | 2.20 | 52,800 | 0 |
| Marius | 179.1 | 650.5 | 1.96 | 47,040 | 0 |

All four closed WAVs satisfied the nonempty 24 kHz mono signed PCM and
maximum four-second bound with exact transport/sample parity. Vosk
recognized the exact six words in every clip. The inferred first word was
at 0.21–0.24 seconds within the audio and the last word ended between
1.65 and 1.83 seconds. The result verifies renderability and an automated
word screen for one native take per voice, not subjective comfort, audible
onset on the user's hardware, sustained performance or a combined native
browser playback trial. No runtime/default or eligibility changes were
made, and the feature remains explicit session-only opt-in.

Reproduce with existing installed assets, no download or provider:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv/Scripts/python.exe -u ops/probe_spoken_wait_stock.py --out .vance/spoken-wait-stock-new-run --rounds 1
```

Evidence: `.vance/spoken-wait-stock-20261128-2/report.json` (4/4 valid,
4/4 exact Vosk, owned native process and both loopback ports closed,
no raw audio stored). The preserved first preflight report
`.vance/spoken-wait-stock-20261128/report.json` has zero rendered rows:
the fixture initially called the existing stop context manager without
entering it and failed before asset verification or native launch. The
corrected invocation did not change the renderer or study gate.

## Combined native offline Studio gate

A separate actual end-to-end pilot used the installed offline Studio
recipe (Vulkan, six model threads, context 4096), the pinned local
Qwen3-4B, real Vosk, the real Pocket renderer, selected Alba stock,
the actual authenticated Studio web socket and a muted owned Chromium
session. The account, inputs and journal were disposable. George
rendered the two public synthetic mic questions locally in RAM; both
passed direct Vosk recognition, and the actual browser capture reviewed
and submitted the **unchanged** exact words: “why is the sky blue” and
“what is a neutron star”. This was normal offline owner mode, not a
research model/profile or mock. No real owner data, provider, mic,
audio storage or human listener was involved.

The explicit checkbox prepared exactly one valid selected-stock
2.12-second wait WAV while idle (782 ms). The real model request was
observed but unmodified. Both calls had an empty action schema; the
startup native readiness canary was recorded separately and was not
counted as an owner turn or supplementary wait model request.

| Observed event | First turn | Second turn (Stop) |
| --- | ---: | ---: |
| Actual marker to one-shot host offer (ms) | 2,953 | 2,015 |
| Turn received to status nonzero browser signal (ms) | 3,068 | 2,056 |
| Offer to status nonzero browser signal (ms) | 24.6 | 16.8 |
| Actual model call wall time (ms) | 10,672 | 2,859 (cancelled) |

The first real answer correctly explained atmospheric scattering of
shorter blue light waves. Its status clip ended before primary speech.
Two actual renderer ranges completed with 146,880 and 123,840 sample
frames and zero browser-reported underrun samples. The first primary
nonzero signal was 11,437 ms from the recorded input activity origin;
the complete visible 222-character reply exactly matched the durable
played prefix. No wait acknowledgment was mistaken for primary speech,
heard-prefix evidence or a turn. The second status was already producing
signal when Stop was clicked: browser pause was invoked 0.4 ms after
the click, the real model call retired with ProviderError, and the
second turn remained interrupted with zero heard characters and no
assistant message or primary playback acknowledgment. There were two
actual owner model requests, one completed, and no tasks, schedules,
provider requests, status transcript or extra model invocation.

All **14** declared integration gates passed on the first native run.
Exact source hashes stayed unchanged; the owned native model and speech
children were reaped, model/speech/asset-bank/relay ports closed, the
recognizer worker exited, and the owned Chrome job closed nine active
processes to zero with root exit 0. This is stronger evidence than the
prior held-model/synthetic-tone exercise, but only one combined native
run and one selected voice. Browser signal, timing and cancellation
events still do not prove physical acoustic hearing, subjective comfort,
less model inference time, a faster primary response across scenarios,
simultaneous listening, or phone transport.

Reproduction with the installed offline assets and no running owner
Studio/warm-model lease:

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv/Scripts/python.exe -u ops/probe_shared_native_spoken_wait.py --out .vance/studio-native-spoken-wait-new-run
```

Exact report and screenshots:
`.vance/studio-native-spoken-wait-20261128/report.json`,
`native-wait-first-signal.png`, and `native-wait-stop.png`.
No changes to runtime or default behavior were needed for this test.
