# Expression sidecar in the local voice lab

## Recover cadence after a busy context check

The preceding browser diagnostic captured `SQLITE_BUSY_RECOVERY`
during the nonblocking cadence context read. The prior wheel used
normal speed and retired the session's analysis, so later measurements
for the same capture were lost. A deterministic injected busy result
reproduced that retirement.

The context check now distinguishes a busy or locked read from a
verified context change. During a busy read, VANCE uses normal speed
and discards the specific cue. A later measurement can affect delivery
after a fresh check confirms the context. The worker rechecks the
capture's current opt-in and permissions before transmitting audio.
An actual context change, mute or other read failure retires analysis.

The fixture exercises normal delivery during the simulated recovery,
no reuse of the discarded cue, and later adaptation on the same
capture after a new measurement. Its simulated non-busy error still
retires analysis. The existing context-switch tests also run against
the wheel.

Ten alternating runs of the browser opt-in check passed 8 of 10 times
on the prior wheel and 10 of 10 on the new wheel. The injected recovery
test measures the cue decision directly. The repeat counts describe
this local run.

A packaged Calendar call with local Vosk, SAPI and the scripted cue
kept the clock reply at 0.9 and the verified receipt at 1.0. The
recognizer matched both openings. One approved Friday fixture event
was verified and the follow-up matched. Live Hume access, physical
calls and human listening remain open. The owner task stayed disabled,
the saved outbound result remained HTTP 403, and spending was $0.

All 755 distinct packaged tests passed. Five focused checks passed
in four repeats. Ruff, targeted mypy, compilation and dependency
checks passed, and all 158 packaged runtime files matched source.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-analysis-recovery
$wheel = (Get-Item .vance/wheels/voice-analysis-recovery/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k busy_cadence_context -k cached_cadence_is_neutral -k normal_command_opt_in -k phone_analysis_cannot test_pilot_voice_analysis test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_voice_capture test_pilot_voice_interruption test_pilot_voice_analysis test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_voice_contention test_pilot_voice_intake_time
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_profiles test_pilot_reply_evidence test_pilot_service
& $python -m unittest -q test_pilot_voice_evaluation test_pilot_expression test_pilot_recognition_worker
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --grade-openings --clock-before-progress --endpoint-ms 720 --analysis fixture
```

Evidence is indexed in `.vance/voice-analysis-recovery-evidence-index.json`.

## Use the saved voice speed for work status

The previous wheel used 0.9 speed for the final verified Calendar
reply in both fresh-cue replays. In both cases, the local recognizer
missed the expected opening. The browser also held an outdated
1.0 setting when the owner had saved 1.1 before releasing playback.
Both cases failed their targeted tests against the prior wheel.

Journal-backed status uses the saved voice settings. The playback
offer refresh reads the status and preferences together. The phone
uses those settings again if verified evidence replaces an earlier
status during synthesis. The rule uses the host's work-status
evidence. A scripted cue can still change the cadence of the
ordinary clock answer, including during the Calendar tool wait.

The paired replay requires byte-identical completed receipt audio
and the same connector outcome in both conditions. The browser
socket fixture confirms that a new explicit speed applies to the
deferred status. The browser timing fixture checks the rate passed
to the speech synthesis API. It uses simulated playback events.

Two blinded pairs and a four-condition fault comparison all
verified the same approved Friday fixture event and matching text.
The recognizer matched the final status opening in all eight calls.
The first packet containing a recognized status word arrived in
1,340 ms median and 1,378 ms nearest-rank p95 from estimated speech
end. The receipt waveform matched within both pairs. The fresh cue
still selected 0.9 speed for the clock in both adapted calls. The
lag, loss and throttle cases matched the completed analysis-off
audio. The local player is
`.vance/voice-receipt-cadence-pair/listener/index.html`. Human ratings
and audible carrier playback remain open.

The first broad browser suite had one intermittent failure in the
existing ordinary opt-in test. Isolated runs passed four of five
times on both wheels. An instrumented rerun captured
`SQLITE_BUSY_RECOVERY` during the nonblocking context read. The
analysis sidecar retired the cue and the reply used normal speed.
The entire 193-test browser and voice group passed on rerun.

No provider traffic or spending occurred. The owner task stayed
disabled and the saved Bandwidth HTTP 403 was preserved.

Packaged verification covered 754 distinct passing cases, including
the voice-group rerun above. Four focused checks passed three repeats.
Three browser mock suites, Ruff, targeted mypy, compilation and
dependency checks passed. All 158 packaged runtime files matched
source.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-receipt-cadence
$wheel = (Get-Item .vance/wheels/voice-receipt-cadence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --grade-openings --clock-before-progress --endpoint-ms 720 --listener-output .vance/voice-receipt-cadence-pair
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --grade-openings --clock-before-progress --endpoint-ms 720 --listener-output .vance/voice-receipt-cadence-repeat
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --grade-openings --clock-before-progress --endpoint-ms 720 --compare-analysis-faults
& $python -m unittest -q -k calendar_status_uses_saved_voice_speed -k loopback_status_waits_for_playback -k streamed_status_replaces_a_proposal -k streamed_status_recovers_when_work_verifies_before_first_audio test_pilot_bandwidth_voice test_pilot_local_voice
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_voice_capture test_pilot_voice_interruption test_pilot_voice_analysis test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_voice_contention test_pilot_voice_intake_time
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_profiles test_pilot_reply_evidence test_pilot_service
& $python -m unittest -q test_pilot_voice_evaluation test_pilot_expression test_pilot_recognition_worker
```

Evidence is indexed in `.vance/voice-receipt-cadence-evidence-index.json`.

## Keep the owner's speed choice through phone playback

The previous wheel sent the slowed waveform if the owner opted out
or explicitly chose a new speed while synthesis was in progress.
It also sent a second adapted packet when opt-out followed the first
packet. Three signed local regressions reproduced those outcomes.

The phone host rechecks current delivery preferences before sending
adapted audio. This uses a local read with no wait for the analysis
worker. If the reply is still unsent, VANCE can synthesize the same
answer once at the saved speed, with the normal voice speed as the
fallback when settings cannot be read. If adapted playback already
began, the host clears the queued remainder and does not repeat the
sentence. The old waveform and the unsent answer are held in memory
for that reply. The replacement makes no new model or tool request.

The Calendar replay now exports a blinded same-voice pair with the
clock question before progress. Its verifier expects the single
interruption in this scenario. A separate replay compares analysis
off with a scripted two-second lag, loss and throttling. It checks
the exact reply text, receipt and follow-up, normal speed in the
fault cases and byte-for-byte equality of the completed reply audio.
The matching gateway traces do not establish what a listener heard.

Seven packaged calls used the same synthetic inputs, local Vosk and
Windows SAPI. Each call completed one approved Friday fixture write
and returned the matching text. The completed replies in the fault
comparison were byte-identical to analysis off and used normal speed.
There is one observation per fault condition.

| Analysis condition | Clock input end to first recognized word packet | Verification start to first progress packet |
| --- | ---: | ---: |
| Off | 1,097 ms | 6,187 ms |
| Two-second lag | 1,129 ms | 6,547 ms |
| Loss | 1,066 ms | 6,016 ms |
| Throttling | 1,129 ms | 6,250 ms |

The blinded pair has two clips with the same input hash and anonymous
A/B labels. The public player contains neither the condition nor speed
metadata. Its nine DOM-mock checks passed. In both fresh-cue runs, the
clock and final status replies used 0.9 speed, while the Calendar
progress reply used normal speed. The local recognizer missed the
expected final-status opening in both slowed runs and passed it in the
two analysis-off runs and all three fault runs. The final reply text
and work receipt matched. Human intelligibility, conversational fit
and comfort still need ratings. The player is
`.vance/voice-cadence-fence-listening/listener/index.html`.

These are local playback-submission and visible fixture outcomes.
Live Hume access, applicable consent, retention and allowance checks
remain open. The protected owner journal still shows HTTP 403. The
owner task stayed disabled and the tests cost $0.

All 753 distinct packaged tests passed. Five focused checks passed on
three repeats. Ruff, targeted mypy, compilation and dependency checks
passed. All 158 packaged runtime files matched source.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-cadence-fence
$wheel = (Get-Item .vance/wheels/voice-cadence-fence/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --grade-openings --clock-before-progress --endpoint-ms 720 --listener-output .vance/voice-cadence-fence-listening
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --grade-openings --clock-before-progress --endpoint-ms 720 --compare-analysis-faults
& $python ops/probe_phone_work_conversation.py --source wheel --model .vance/vosk-acoustic-window/6 --grade-openings --clock-before-progress --endpoint-ms 720 --analysis fixture
& $python -m unittest -q -k during_synthesis_replaces_unsent_audio -k opt_out_clears_already_queued -k phone_analysis test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_voice_service test_pilot_voice_capture test_pilot_voice_interruption test_pilot_voice_analysis test_pilot_local_voice test_pilot_voice_worker_storage test_pilot_voice_contention test_pilot_voice_intake_time
& $python -m unittest -q test_pilot_privacy test_pilot_presence test_pilot_context_handoff test_pilot_company_controls test_pilot_revisions
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_sms_parts test_pilot_profiles test_pilot_reply_evidence test_pilot_service
& $python -m unittest -q test_pilot_voice_evaluation test_pilot_expression test_pilot_recognition_worker
```

Run outputs are indexed in `.vance/voice-cadence-fence-evidence-index.json`.

## Retire analysis when the conversation context changes

Browser and carrier capture now bind the analysis worker's preference
reads to the context saved at capture start. A change of context retires
the pending open or queued audio from the former capture. Opt-in in the
new context cannot revive it. Before applying a cached cue, the voice path
checks the current context with a local read that does not wait on the
analysis worker. A stale or unavailable context check keeps delivery at
the normal settings. The existing mute and shared-room review rules still
apply.

Two signed Bandwidth loopback cases held the worker before provider open
and before sending its first queued chunk. An authenticated private
context change landed while the worker was held. The previous package
opened the old capture and sent a queued 100 ms fixture audio chunk in
the respective cases. The new package opened zero transports in the
first case and sent zero frames in both. A separate case confirmed that
the old cached cue selected 0.9 speed after the context changed. The new
delivery path returned 1.0 while the settings worker was still held.
There was no new conversation, proposal or text from either retired
phone capture. These are synthetic protocol and privacy regressions.

```powershell
$python = './.venv/Scripts/python.exe'
& $python -m pip wheel . --no-deps --wheel-dir .vance/wheels/expression-context
$wheel = (Get-Item .vance/wheels/expression-context/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k phone_analysis_cannot -k cached_cadence -k slow_initial -k analysis_worker test_pilot_bandwidth_voice test_pilot_voice_analysis
& $python -m unittest -q test_pilot_expression test_pilot_voice_analysis test_pilot_local_voice test_pilot_voice_capture test_pilot_recognition_worker test_pilot_voice_evaluation
& $python -m unittest -q test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_company_controls test_pilot_context_handoff test_pilot_privacy test_pilot_presence test_pilot_voice_service
& $python -m unittest -q test_pilot_rbm_runtime test_pilot_bandwidth_integration test_pilot_messages test_pilot_rbm
& ./.vance/activity-env/Scripts/python.exe ops/probe_phone_expression.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --input .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav
```

On the exact wheel, ten matched runs used actual Vosk and Windows SAPI
through the local carrier socket. The nine neutral cases returned
byte-identical audio. First submission after estimated speech end took
782 ms median and 814 ms nearest-rank p95 in those cases. The one fresh
adapted reply used speed 0.9 and submitted at 767 ms. The blocked reader
kept the original speed and did not delay the reply waiting for a cue.
These are socket-submission measurements on the pinned synthetic input.

The wheel passed 618 distinct tests, including the complete 164-case
phone suite. All five focused cases passed four packaged runs. All 158
runtime files matched source. Lint, formatting, targeted typing,
compilation and dependency checks passed.

The owner task stayed disabled. There were zero external actions and $0
spent. Live Hume still needs independently verified entitlement, consent,
retention and a $0 allowance. Physical listening and carrier timing
remain open. Runs and hashes are indexed in
`.vance/expression-context-evidence-index.json`.

## Bandwidth phone-audio comparison

The explicit Bandwidth loopback host can exercise the existing
Expression Measurement parser with a non-network fixture. After
decoding 8 kHz μ-law to 16 kHz mono PCM, it offers the same frames
that enter Vosk to a bounded worker. The actual frame bytes matched
the recognized prefix in the replays. The capture loop never waits
for a cue. A cue can only adjust synthesis speed for its own turn.
Explicit speed and opt-out take precedence. An interruption
invalidates the old capture, and a late cleanup can only retire its
own binding. Audio, scores and capture identifiers stay out of the
durable journal.
[Hume realtime input format](https://dev.hume.ai/expression-measurement/docs/for-coding-agents).

The source and exact wheel each ran the same ten synthetic conditions
with real Vosk, real Windows synthesis and a real loopback WebSocket.
All 20 used the same input and reply text. The two fresh opted-in
confusion fixtures selected 0.9 speed and each rendered 26,992 μ-law
samples. The 18 other trials rendered byte-identical 24,712-sample
replies at normal speed. They covered absent analysis, opt-out before
and during capture, explicit speed, delayed measurements, provider
loss, throttling, overlap and a deliberately blocked settings reader.
The blocked reader was still held when the reply reached the socket.

Neutral speech submitted at 822 ms median and 955 ms nearest-rank
p95 across 18 trials. The two adapted submissions took 813 and 830 ms.
These are synthetic time-question runs measured from estimated
end of speech to first WebSocket submission. They compare audio
delivery and timing. Listener comfort and real Hume benefit still
need blinded listening and account-specific access, consent, budget
and retention evidence. The configured carrier path has no live
analysis transport enabled. Hume bills media duration on billed runs.
[Hume billing](https://dev.hume.ai/expression-measurement/docs/billing).

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_voice_analysis test_pilot_local_voice test_pilot_recognition_worker
.\.venv\Scripts\python.exe ops/probe_phone_expression.py --source source --model .vance/assets/vosk-model-small-en-us-0.15 --input .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-expression
$env:PYTHONPATH = '.vance/wheels/phone-expression/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_phone_expression.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --input .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav
```

The first native probe counted Vosk's warm-up frames and used a
fixture opt-out point that arrived after a native endpoint. The
corrected probe records actual capture frames and changes settings
after the first observed analysis frame. The owner service stayed
disabled with zero live provider requests and zero spend.

## Browser voice lab

In the dry-crew shared-room context, the browser keeps transcript review
available and opens no expression transport. The saved account preference
still applies to private captures. [Shared-room replay](drycrew-speech-review.md#keep-expression-analysis-off-in-the-shared-room)

November 17, 2026. Partial Batch B implementation and local synthetic evidence.
The [same-voice listening evaluation](voice-listening-evaluation.md) now supplies
14 matched synthetic pairs, an offline blinded player and provenance-aware rating
import. Human ratings and live Hume comparison remain unproven.
All A/B/C acceptance gates remain open. No live Hume access or human listening
benefit is established by this increment.

The actual browser WebSocket capture path now feeds `CaptureAnalysis`, which
uses the existing `HumeExpression` parser and `ExpressionSidecar`. The lab can
construct only a non-network fixture transport and fixture permit. It cannot
construct a live Hume socket, read a key, grant live consent or activate billing.
The normal lab still works with analysis off, including when an analysis
preference is enabled but no fixture was selected by the local launcher.

## Reproduce

Reuse the existing environment and ASR asset; no new download is needed here:

```powershell
./ops/vance-voice-lab.ps1 -FixtureAccount -AnalysisFixture hesitation -Minutes 15
# Open the reported private session URL; type: voice analysis on
# Explicitly start the microphone, or use synthetic local test inputs.
# voice analysis off stops analysis. End private session stops capture/playback.
```

Other scripted cases include `confusion`, `overlap`, `lag`, `loss` and `throttle`. The page explicitly
labels these as synthetic cues, not measurements of the person. No preference
alone opens a network connection. Starting another capture creates a new binding;
if prior cleanup has not finished, that capture proceeds without fresh analysis.
There is no automatic reconnect, replay or renewal inside a failed capture.

## Timing, identity and authority

- Each capture has an opaque ID, session, generation and `unverified-input` source
  label. This label does not identify a person. Shared-microphone diarization and
  second-speaker detection remain unimplemented and require evaluation.
- The worklet sends exact 100-ms mono s16le/16-kHz frames. The server anchors the
  first packet at receipt minus its duration, then follows exact sample offsets.
  This is a receipt-time estimate, not an acoustic/cross-device clock measurement.
  Malformed packets close capture. Gaps, old media, overflow and expiry retire
  analysis rather than join unrelated audio or replay it.
- The analysis worker paces queued packets at their audio duration. The voice
  producer never sleeps for analysis. Queues remain bounded; stale results and
  unfinished analysis cannot hold up a reply. Fixed failure categories are safe
  status metadata; arbitrary provider errors, PCM and scores are not logged.
- An ASR segment boundary no longer ends a conversation turn. Browser silence
  patience or explicit Finish owns completion and joins recognizer fragments.
  This matters for in-sentence pauses; physical-mic calibration remains open.
- A fresh current cue may add at most 200 ms of silence or apply a temporary 0.9
  playback-rate factor to the same installed voice. Explicit patience controls win.
  Explicit saved speed wins, including 1.0. New `voice.speed_explicit` distinguishes
  chosen speed from a filled default; old stored speeds are conservatively explicit.
  `voice speed adaptive` resets speed to normal and permits these opt-in temporary
  adjustments. Wording profile/reset remain separate from voice and analysis.
- `-AnalysisFixture overlap` returns a scripted `multiple speakers` score together
  with strong expression scores. The local cadence policy stays neutral. Crowd,
  strong background noise and unintelligibility follow the same policy. The
  fixture simulates an attribute response. It provides no speaker identification
  or measurement of the recording.
- Simplification and check-in hypotheses from the component are not applied by
  this lab: it cannot rewrite verified text, append a question, alter a payload,
  approve work or grant the model authority. No additional inference call is used.
- Interruption, typed replacement, transcript edit, context change, disconnect and
  expiry invalidate capture analysis. Exact manually reviewed transcript text may
  retain its capture binding; edited text drops it. A late or >1.5-second-old cue
  cannot affect a later reply. Playback still commits only acknowledged prefixes.
  Stopping speech/capture never proves external work was cancelled.

## Evidence and limitations

### Hold the analysis preference reader while voice continues

The browser checks analysis consent with the normal authenticated session
read after receiving a message. Capture start and cadence use those
already-read preferences. Reply delivery uses the same current settings
read that supplies the voice and speed. The analysis worker verifies
consent separately before opening its provider and sending media.
An observed opt-out retires the queue before the next frame offer.
Unavailable or expired cues produce neutral delivery, and explicit speed
still wins.

The previous package stalled on an independent analysis preference read
at both capture start and while applying a cue. The two automated
regressions hold that read and verify capture and reply progress. One
tracks opt-out during the stall and checks that no additional frame is
sent. The other closes the capture before the held startup check returns
and verifies that the abandoned worker never opens its transport.

The matched loopback trial sent the same synthetic clock question through
real Vosk. Each condition used three trials per implementation. The prior
package had zero capture acknowledgments before release during startup,
and zero replies before release in the mid-capture opt-out trials. Two of
the latter audio captures expired and recovered through typed input. Every
updated source and package trial kept the exact transcript, exact reply and
saved playback acknowledgment. The revised voice path made zero calls to
the held analysis reader. All queues closed empty.

| Finish to reply text while analysis remained held | Source median / p95 | Wheel median / p95 |
| --- | ---: | ---: |
| Initial preference check | 103.6 / 107.6 ms | 76.0 / 128.9 ms |
| Opt-out during capture | 110.5 / 115.7 ms | 91.3 / 113.7 ms |

p95 uses nearest rank with three trials per cell. The timing measures
the local transcript and reply boundary with a controlled stall. Voice
render, human listening, Hume access and carrier acceptance remain open.
All runs used scripted analysis, zero model inference, zero tasks, and $0.
The full pilot passed 981 tests with two scheduler skips. The final package
passed 144 checks and matched all 150 source paths. Lint, formatting,
targeted typing, compilation and dependency checks passed.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_voice_analysis test_pilot_expression test_pilot_voice_evaluation -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/analysis-foreground
.\.venv\Scripts\python.exe .vance/check-analysis-foreground-wheel.py
.\.venv\Scripts\python.exe .vance/probe-analysis-foreground.py source
```

The native driver also accepts `baseline` and `wheel` to import the
corresponding package. Keep the older capture failures visible when
comparing the runs. The next Batch B check needs the same-voice listening
rehearsal, and an account with verified Hume entitlement, consent and $0
eligibility before transmitting any real audio.

### Separate recognition and expression queue timing

The browser now queues audio for recognition before offering it to expression
analysis. The analysis offer checks the current capture binding and uses a
bounded memory queue. Its worker checks account, session and preference state
in one read immediately before dispatch. Current authorization is also checked
when a fresh cue is applied. Without a cue, delivery stays at the user's
settings without reading analysis preferences. The newest cue is kept in one
place until it expires or the capture retires. No audio or scores enter
durable storage.

Sidecar snapshots report the maximum time from offer to dispatch and from
capture timestamp to dispatch, plus the first retirement reason. Recognition
reports its queue and host acknowledgment times independently. A closed worker
can still report that it retired for backpressure.

Matched loopback runs replayed the same 13.8-second synthetic clip through
real Vosk and scripted cues. The fixture added 45 ms to preference reads
throughout the analysis worker and in short windows for the capture host.
The following values are observed ranges over two like-for-like runs per
contended group. No test used human audio, a provider, a model or external work.

| Measure under read contention | Prior wheel | Updated source |
| --- | ---: | ---: |
| Exact transcripts | 2 of 2 | 2 of 2 |
| Frames passed to analysis, of 138 | 13 in each run | 16 in each run |
| Maximum recognizer queue wait | 103–105 ms | 54–55 ms |
| Maximum host acknowledgment wait | 53–133 ms | 56–59 ms |
| Finish to reviewable transcript | 131–135 ms | 41–44 ms |

The updated source also transcribed all eight clips across quiet, contended and
default-clock groups. Three quiet overlap runs offered all 138 frames and sent
135–137. In one analysis-off trial the prior wheel hit a decoder backlog when a
native decode took 721 ms. All updated trials completed; the small samples and
concurrent regression work do not establish a population latency improvement.

Under sustained read contention the analysis queue still reaches its bound.
In two follow-up runs the worker sent 15 frames, reported backpressure after
closing, and left the queue empty. Both transcripts matched. Three separate
account-epoch rotations closed the associated local session, rejected later
media and cleared the cue. All of these runs used synthetic frames.
The separate no-model PowerShell launcher probe still hit
`capture-recognition-backlog` in isolation with both the prior wheel and
updated source. Both launchers exited cleanly. Full pilot verification had
844 passes and two scheduler skips. The final wheel passed 122 checks and
matched 143 source paths.
For the next local check, inject a delay into one native decode in the middle
of the same clip with analysis off and on. Verify the exact transcript when
the queue recovers, and the typed fallback when the capture retires. Human
listening and live provider acceptance remain open.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_expression test_pilot_voice_analysis test_pilot_voice_capture test_pilot_voice_evaluation test_pilot_voice_contention -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/voice-queue-verified
```

### Pacing under transport delay

The worker paces sends from monotonic media deadlines. Time spent writing a
frame counts toward its interval. Small wakeup delays can use the next deadline;
a larger overrun resets it from the actual dispatch time. The adapter's realtime
rate and capture freshness checks still apply. A poll that sees revocation
after the session has already retired does not report a new provider failure.
[Hume realtime send rate](https://dev.hume.ai/expression-measurement/docs/audio/realtime#send-rate).

Two regression cases failed on `31dcfc3` and pass with this change. In the
controlled clock case with 30 ms transport overhead, 10 ms wakeup delay and
one 180 ms transport stall, ordinary send gaps dropped from 140 ms to
100–110 ms. The stall gap dropped from 290 ms to 180 ms. Explicit cancellation
during a poll yields clean shutdown with no new permit-loss report.

Five matched Vosk and loopback WebSocket conditions completed three transcripts
with the preceding wheel and five with the updated source. All three short
analysis captures on updated source ended without a provider-side error. The
13.8-second synthetic overlap replay produced a complete transcript, but its
sidecar stopped after 37 of 138 frames because the next frame was stale. The
higher-resolution clock trial still hit recognition backlog in two captures.
These small, sequential runs overlapped regression work and serve as failure
reproduction. There were zero model requests, external tasks or provider calls.
The next local check is to measure recognition and sidecar queue delays
independently during an isolated long replay and under controlled contention.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_expression test_pilot_voice_analysis test_pilot_voice_capture -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/expression-pacing
```

The documented [local CLI probe](local-voice-lab.md) now also works with the
prepared recognition worker and a model-free lab. The native PowerShell
fixture launcher and the actual CLI probe verified the full synthetic transcript
and three exact style previews, with no action or model usage.

### Recording quality and retirement

The November 19 increment reproduces four failing checks on the prior code and
passes them on the current code. Results wider than the documented 10-second
window are ignored. Retirement drains pending PCM, and a result returned by a
provider poll after retirement cannot publish for playback. The loopback overlap
fixture receives measurements, keeps capture running and preserves neutral
delivery. Raw media and cue scores stay out of durable state. The 59 focused
tests and 100 packaged checks include the new regressions. These checks used
synthetic cues and no provider access.

One matched replay through real Vosk and loopback WebSocket produced the same
nonempty transcript with analysis off, scripted hesitation and scripted overlap.
Hesitation added silence on 44 capture updates. Overlap received 28 measurements
and added no silence before analysis ended with a stale-frame category. Both
sidecars closed with zero queued frames, and the replay produced no tasks or
model calls. Earlier attempts encountered recognizer startup, a capture error,
and a permit error during retirement. The matched run establishes the local
cadence decision with synthetic cues; reliable long-capture timing and human
listening remain open. Raw replay evidence stays in `.vance/`.

Fifteen new tests drive actual loopback voice WebSockets, the real Store/shared
proposal path and the real expression parser with scripted local transport.
They cover opt-in/default-off, ordinary command opt-in, explicit speed/reset,
bounded delivery, ASR segment patience, manual transcript edits, interruption,
provider loss/throttle/lag, opt-out, stale cues during slow reasoning, malformed
audio, worker pacing, unchanged proposal payload and ungranted approval. Disconnect
fences the shared session before waiting for sidecar cleanup, so a late model plan
cannot persist a proposal while the provider is being closed.
Fifteen JavaScript VM groups exercise the actual browser source, local voice
selection, bounded rate, capture callbacks, explicit patience, stale cues,
playback cancellation and sample alignment. They are not native listening tests.

The existing 46-frame synthetic speech clip was also replayed through real Vosk
and the actual WebSocket path with analysis off, scripted hesitation and scripted
loss. All three produced the same transcript. The paced hesitation run offered
46 frames, sent 41, produced 41 measurements and applied extra silence on 45
capture updates; reused fresh cues can span updates. Five tail frames were not
sent when the typed marker retired capture (four queued, one worker-held). Nothing
was replayed. The loss run retained a fixed send-unavailable category and the
conversation continued. All three closed their workers and created zero tasks,
model usage rows, provider calls or actual spending.

Typed deterministic greeting protocol timings **after** capture, five samples
per condition: off median29.2/p9544.0 ms; hesitation39.2/47.2 ms; loss40.6/48.8 ms.
These are separate small runs, not a controlled performance/benefit comparison,
speech-to-first-audio measurements, human comfort ratings or phone evidence.
Private raw evidence is `.vance/voice-analysis-asr-paced-evidence.json`. The earlier
unpaced report and failed regression are preserved: the former processed only one
frame before retirement, and the latter missed one expected adaptive reply.
The pacing fix addresses that observed integration failure rather than masking it.

Reproduction checks:

```powershell
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p test_pilot_voice_analysis.py -v
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p test_pilot_expression.py -v
.\.venv\Scripts\python -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python -m mypy prototype/imperium/pilot/audio.py prototype/imperium/pilot/expression.py prototype/imperium/pilot/profiles.py prototype/imperium/pilot/voice_analysis.py prototype/imperium/pilot/local_voice.py
```

Full frozen regression/build results and commit are in `../PROJECT_STATE.md`.
Next: prepare same-voice evaluator-blinded local clips and listening tasks covering
quiet speech, accents, code-switching, noise, hesitation and interruptions. Keep
fixture-versus-live and machine-versus-human evidence distinct. Real Hume remains
gated by separate verified product entitlement, current retention/deletion,
session consent and $0 eligibility. Owner microphone, carrier conversation,
approved action/follow-up text and subjective comfort remain unverified. The
recorded SMS403 and native iPhone channel dependencies are unchanged.
