# Same-voice local listening evaluation

November 17, 2026. Partial Batch B engineering evidence. The full goal and all
A/B/C milestones remain open. This supplies a reproducible comparison artifact
and honest rating collection; it does not establish human comfort or Hume benefit.

## Build and listen locally

Use the existing environment and installed Windows voices. This command creates
a **new** run directory; it refuses to overwrite an existing run:

```powershell
.\.venv\Scripts\python -m imperium.pilot.voice_evaluation build --output .vance/my-new-listening-run --renderer ops/render_voice_eval.ps1
```

Open `listener/index.html` in that run directory. It is one self-contained offline
file with embedded PCM WAV audio and no server, microphone, remote asset, telemetry
or upload. The content security policy permits only its hashed script, local style
and embedded audio. The operator-only `private-key.json`, synthesis plan, individual
WAVs and journal remain outside `listener`; do not include them when blinding a
listener. The operator can see the key; this is not double-blind or cryptographic
protection against an operator changing the experiment.

Each pair uses the same synthetic input samples, exact reply text, assistant voice
and declared fixture action state. A/B position is randomized and balanced across
the 14 pairs. Only the optional delivery adjustment changes: at most200 ms extra
authored silence or requested0.9 synthesis speed. Explicit speed and silence/mute
take precedence. Inputs use Microsoft Zira Desktop and assistant replies use
Microsoft David Desktop by default; only already-installed enabled voices are
accepted. Change them explicitly with `--assistant-voice` and `--input-voice`.
These local SAPI clips are a reproducible baseline, not the final expressive voice.

The actual `CaptureAnalysis`/Hume parser/sidecar derives delivery using synthetic
PCM, scripted non-network fixtures and explicit presentation opt-in. No Hume key,
live permit, account worker, connected tool, owner Store or model is constructed.
Fixture contracts include proposed, fresh-review-required, uncertain and muted
states. They are fixed scripts, not newly executed or verified external actions.

## Audio captured from the signed phone loopback

The phone probe can build the same standalone A/B player from a real local
Vosk turn and the exact Windows SAPI audio received over the signed Bandwidth
loopback WebSocket. It accepts only the pinned synthetic time-question WAV for
listener export. It checks the recognized text, selected voice and every
`playAudio` payload through the final chunk. The Store records one user turn
and zero model calls, work tasks or provider operations for each capture.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_phone_expression.py --source source --model .vance/assets/vosk-model-small-en-us-0.15 --input .vance/speech-path-v2-native/17ec822ca5b43f7ccba915dd.wav --listener-output .vance/phone-listening-new
```

The six pairs use the same local-clock reply in Microsoft David Desktop.
Three pairs compare neutral with a fresh scripted adjustment on clean, quiet
or noisy input. Three controls compare neutral with a lagging cue, a failed
sidecar, or an explicit speed override. A/B positions are balanced and random.
All six use the same 600 ms authored gap to isolate delivery. Measured phone
loopback submission time stays in the private key. The WAV preserves the
complete loopback reply after deterministic 8 kHz μ-law to 16 kHz PCM conversion.
It plays as a continuous clip, so it cannot reproduce carrier jitter or confirm
what an owner heard.

Share only `listener/index.html`. The grader below also verifies this bundle.
Keep the general multi-task listening corpus for interruptions, conversation
and work outcomes. Natural speakers, actual carrier hearing, independent
listener feedback and a live Hume comparison remain open.

Source and the exact wheel each produced six pairs. Across 24 replays, the
three adjusted conditions increased the reply from 24,712 to 26,992 μ-law
samples in each run, a 285 ms difference at 8 kHz. The three control pairs
per run were byte-identical. Pooled first submission was 829 ms median and
861 ms p95 for neutral speech (18 samples), and 836 ms median and 861 ms p95
for adjusted speech (six samples). These are descriptive loopback timings.
The actual player passed nine DOM-mock checks with the captured bundle
embedded. The wheel graded the export as two fixture rows and zero human
ratings. The checked bundle is `.vance/phone-listening-wheel/listener/index.html`.

## A full Calendar correction and follow-up

Use the same local Vosk model and installed Windows voices. This probe
synthesizes its own caller audio and opens a temporary signed loopback session.
It uses the production Calendar connector against the fixture HTTP service.
The analysis condition uses scripted non-network cues.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --source source --model .vance/assets/vosk-model-small-en-us-0.15 --listener-output .vance/phone-work-listening-new
.\.venv\Scripts\python.exe -m unittest test_pilot_bandwidth_voice test_pilot_voice_evaluation test_pilot_calendar_plan -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/phone-work-listening
$env:PYTHONPATH = '.vance/wheels/phone-work-listening/vance_pilot-0.1.0-py3-none-any.whl;prototype/tests;ops'
.\.venv\Scripts\python.exe ops/probe_phone_work_conversation.py --source wheel --model .vance/assets/vosk-model-small-en-us-0.15 --listener-output .vance/phone-work-listening-wheel-new
```

One caller asks to schedule Radio practice on Thursday, interrupts the initial
proposal with “wait,” and corrects it to Friday in the same turn. A fixture SMS
delivers a fresh review and approves the revised action. The connector's
verification read is deliberately held. The caller interrupts the pending update
with a time question, then asks for the saved result after verification finishes.
The fixture checks a single Friday write, zero Thursday writes, exact start and
end, zero attendees and a matching follow-up SMS delivered to the fixture owner.

The probe checks the two cleared reply prefixes and compares every received
chunk of the other three replies with the rendered waveform. The listener
file reconstructs a mono mix from local send/receive times and truncates
queued assistant samples at each observed clear. It represents a local client
reconstruction. Receiver playback delay, carrier acoustics and audio actually
heard by a person are still unmeasured. The two independent replays may have
different submission times. Use the private report for timing and exact
fixture receipts. The listener gets only `listener/index.html`.

The comparison holds reply text, voice, approval sequence and verified
fixture outcome constant. The observed speech speeds are compared per reply.
The pending update uses the existing neutral renderer. The final reply still
takes about 18 seconds of speech at neutral speed, before network scheduling.
Shorter spoken receipt wording and the 300 ms interruption target remain
open. Actual human feedback, live Hume eligibility and an owner call are
needed for Batch B acceptance.

Both conditions passed on source and wheel for four calls. The final saved
result took 951 ms median and 1,019 ms p95 to first WebSocket submission
(n=4). The estimated interruption onset-to-clear was 824 ms median and
836 ms p95 (n=8). The deliberate Calendar hold was 8.09 s median and
8.29 s p95 (n=4). The completed saved-result waveform was 18.23 seconds
at neutral speed and 19.91 seconds with the scripted cue. Human hearing
still needs a listener or carrier playback observation.
The checked wheel player is `.vance/phone-work-listening-wheel/listener/index.html`.
Its first-pair export passed the existing DOM-mock checks and the wheel
grader reported two fixture rows and zero human ratings.

## Rating and reporting

The player shows one pair at a time. Ratings start blank and become available after
that clip's browser `ended` event. Only one clip plays at a time; Stop, navigation
and page exit pause/reset playback. Conversations can be skipped. A downloaded
export contains only completed pairs and an anonymous per-page listener ID, with
scores for comfort, perceived listening, patience, fit, timing and agency, plus
bad-adaptation and honest-work-support choices. It requires the listener's explicit
self-report that they listened. No browser storage, free-text notes, recordings,
contact identity or condition labels are included. Ratings disappear on page close
unless downloaded. Browser events/self-report cannot prove someone actually heard
the audio, establish participant identity or measure wellbeing.

Grade actual listener exports using an explicit source label:

```powershell
.\.venv\Scripts\python -m imperium.pilot.voice_evaluation grade --run .vance/my-new-listening-run --ratings path/to/listener-ratings.json --source human --output .vance/new-listening-report.json
```

Use `--source fixture` for test/automation exports. The grader keeps fixture rows
separate from self-reported human ratings. It rejects mismatched bundles, unknown
clips, partial rated pairs, duplicates, repeated listener IDs, invalid scores,
missing playback/listening claims, extra fields, duplicate JSON keys and nonfinite
numbers. It verifies the actual media hashes, sample counts, input PCM prefixes,
silent separators, matched voice/contract metadata and player hash. Input files
cannot authorize tools. Output files are created exclusively. Partial render
failures preserve a failed journal and files for inspection; failed/invalidated
runs cannot be graded. An existing output run/report is never overwritten.

Reports include per-condition descriptive scores/counts and paired differences
with sample sizes. They do not infer statistical significance, population benefit,
clinical outcomes or real action success. Acceptance remains explicitly unproven
even when all imported ratings are positive.

## Current observed evidence

The verified private run is `.vance/voice-evaluation-verified`:

- 14 pairs/28 mono s16le16-kHz WAVs,6,803,312 bytes of audio. Five pairs change
  speaking rate, three add200 ms and six are byte-identical controls. Inputs,
  contract digests and assistant voice match within every pair.
- The five rate-adjusted replies are9.34–9.55% longer than their neutral matches.
  This measures rendered sample durations, not model/tool/transport latency,
  speech-to-first-audio or interruption stopping time. Authored gaps are synthetic.
- The first renderer used neutral SSML `rate="0%"`, which this installed backend
  rendered much slower than `-10%`. That invalid corpus remains preserved as
  `.vance/voice-evaluation-local-v1`, with an invalid-acoustic-rate journal. Neutral
  now omits the rate element. A build/verify gate rejects inverted or excessive
  rate comparisons. The local method is [SpeechSynthesizer.SpeakSsml](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer.speakssml).
- Native Chrome played both first-pair clips in the corrected v2 corpus to its
  `Playback completed` states, enabled previously disabled blank controls and
  refused export without the listening checkbox. No comfort choices or listening
  claims were submitted. This proves UI/playback-state behavior, not human hearing.
- Final v3/verified markup replaces poorly flowing floated fields with grid rows.
  Computer Use stopped during v3 navigation because its safety layer could not
  confidently determine Chrome's current URL on Windows. That final native layout
  recheck is **unverified**; it was not bypassed. Source VM tests and artifact checks
  remain separate evidence.
- Twenty new Python tests pass, including real sidecar derivation, tamper/duplicate
  rejection, input-sample proof, rendering bounds, literal template text, interrupted
  output and honest provenance. Nine new JS VM groups exercise the actual player
  source, playback gates, pause/navigation, partial export and explicit listening.
  A VM export was graded against the real verified bundle as `fixture`: two
  automated rows/one pair, **zero human ratings**, acceptance not established.
- Frozen full regression:420 collected,418 passed/two existing scheduler skips,
  114.316 s. Six-module mypy, lint/format, compile, dependencies and isolated wheel
  pass; whole-package mypy keeps the same57 old diagnostics. Package/evidence hashes
  and commit are recorded in the newest `../PROJECT_STATE.md` and private index.

The corpus covers synthetic quiet/noisy input, pauses/“uh”, names and code-switch
text, neutral/flat wording, excitement/irony wording, backchannels, correction,
uncertainty, explicit speed, ending and human-priority silence. Text or basic TTS
does not establish authentic accents, code-switching, excitement or sarcastic vocal
delivery. Shared-room speakers, echo, clipped consonants, genuine interruption,
phone-quality/jitter and physical-mic calibration still need corresponding evidence.

## Remaining gates and next step

Actual human listening/rating is pending; do not fill it in with model judgments or
test exports. Owner microphone/carrier conversation, repeated authorized actions
and matching handset follow-up remain separate. Live Hume comparison still needs
verified product access, current retention/deletion, consent and $0 eligibility.
Audio Decisions access/ratings remain independently unknown. Nothing in this work
changes those gates, the original uncertain SMS journal, recorded SMS403, disabled
owner runtime, SMS0 or the $0 spending cap.

Next independent engineering work: exercise synthetic phone-quality/jitter/noise
and interruption cases through the actual streaming harness, grading transcript,
heard history and exact proposal state. Keep the finished listening bundle usable
offline while final native recheck and human listening await suitable access.
