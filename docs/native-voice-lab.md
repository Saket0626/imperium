# VANCE audio-native voice lab

The lab runs **LFM3-Audio-2B** on this Windows laptop. Chrome streams
16 kHz microphone audio to the model, which generates 24 kHz speech
and reply text. The same session carries earlier turns. Automatic
turns follow the selected reply timing. An intentional interruption
clears scheduled audio and can cancel the response in the model.
The web session is local, ephemeral and isolated from VANCE accounts,
stored memory and tools. [Liquid model](https://huggingface.co/LiquidAI/LFM3-Audio-2B)
· [Realtime protocol](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md#realtime-conversation).

## Run on the current checkout

Use the existing signed Ollama-bundled llama-server `0.9.0-dev`,
build `6c01da627`, and the `websockets==15.0.1` voice lab environment.
The two local GGUF files come from public
[Liquid release `39670cb`](https://huggingface.co/LiquidAI/LFM3-Audio-2B-GGUF/tree/39670cb5c42e9c4bfe046519ba7ffbe47f9552ad).
Their SHA-256 values were verified before execution.

| File | SHA-256 |
| --- | --- |
| `LFM3-Audio-2B-Q4_K_M.gguf` | `9a773289bd321ed879cd3a76545f6aca506e403851a45fb315420aee45625be2` |
| `mmproj-LFM3-Audio-2B-Q4_K_M.gguf` | `1a3a895160aad17c1f52117a6ee4cea8e68988651ea5a33c5b990539e8eae81d` |

```powershell
$python = '.vance/activity-env/Scripts/python.exe'
$server = '.vance/assets/ollama-v0.40.16-cpu/lib/ollama/llama-server.exe'
$assets = '.vance/lfm3-audio-gguf'
& $python -u ops/vance_native_voice_lab.py --server $server `
  --model "$assets/LFM3-Audio-2B-Q4_K_M.gguf" `
  --projector "$assets/mmproj-LFM3-Audio-2B-Q4_K_M.gguf"
```

Open the private link printed by the command, select **Start
conversation** and grant microphone access. **Finish turn** ends
the current utterance. **Interrupt** clears audio immediately and
requests model cancellation when a reply is in progress. **End
session** releases the microphone and clears the visible conversation.
Keep the terminal running while using the page. Each launch prints
a new private link.

## Recoverable microphone and audio startup

The former room opened the model connection without checking that the
browser's `AudioContext` had actually started. It then showed Listening
before the first worklet PCM frame; a suspended context or no input could
leave a dead session open. Its Enable audio fallback also reported Listening
without confirming microphone frames. The current room instead:

- Starts only on explicit **Start conversation**. It requires a running
  context within 2.5 seconds before opening the local model WebSocket.
  Microphone permission is requested only after the authenticated relay's
  readiness message. Pending startup has an immediately available **End
  session** control. No automatic microphone reacquisition.
- Separates connecting, permission, worklet setup and checking input from
  Listening. The first valid worklet PCM frame (including silence) is
  required before Listening. The 38-second relay readiness bound respects
  the existing relay's worst-case setup limits; worklet setup and no-first-
  PCM have separate bounded five- and three-second waits. A missing or
  denied device, audio failure or stalled input releases owned resources and
  leaves Start available with actionable guidance.
- Fences the exact context, socket, microphone and startup epoch. Unexpected
  device ending or context suspension immediately retires the isolated
  session; late permission, input and playback events cannot affect a new
  explicit retry. Stop playback detaches old completion callbacks. The
  speech threshold, timing modes, deferred turns, manual finish and actual
  model cancellation path are unchanged.

This lab stays separate from the authenticated shared work voice. It has no
accounts, external tools or durable personal memory. The shared Studio's
separately verified microphone recovery protects submitted work and allows
text fallback; this ephemeral audio-native lab instead fully retires its
disconnected conversation. Neither change proves which voice is more human
or whether a physical microphone works on a particular device.

### Recovery fixture evidence

The exact isolated lab controller passed 11 deterministic V8 cases:
activation timeout/rejection, relay readiness timeout and stale open,
permission denied/missing/busy with retry, late permission and duplicate
ready, worklet startup timeout, no-PCM timeout/retry, context/track loss
and stale callbacks, and the existing manual turn-tail/interrupt/late
playback path. Node was unavailable on this shell PATH; the reusable test
function ran in the available V8 engine. Both existing exact asset tests pass.

One actual muted Chromium run passed nine gates in 9.063s with the production
isolated page, token/origin-checked local relay, actual capture AudioWorklet,
Web Audio and a synthetic loopback realtime peer. Scripted blocked audio
activation opened zero model sessions and did not request a microphone.
Denied permission and suppressed PCM released the relay/device. The
successful synthetic MediaStream retry delivered real worklet frames and
reported Listening; silent frames produced no model input. Actual synthetic
track removal and `AudioContext.suspend()` retired their own sessions. A
late permission after End stopped its stale track. The final retry passed a
real worklet manual turn, four synthetic input frames, a fixture model
response and one exact cancellation; the deliberately late output after
cancel scheduled no additional playback. End removed the visible ephemeral
conversation and all six loopback relay sessions closed. The peer verified
the actual `tool_choice: none` setup and no-app instructions. The test never
connected a real provider or model and never used a physical microphone.

Strict owned Chromium closure: acknowledged Browser.close, 22 total to
zero active processes, root wait and exit code 0, no forced termination.
The local fixture peer and relay threads closed. The two local screenshots
were reviewed for failure/ready status and retry controls. Private evidence:
`.vance/native-lab-recovery-20261128/report.json`, ownership marker and
screenshots, including tested source hashes. No raw input was persisted.

```powershell
node ops/test_native_voice_lab_recovery.mjs
.\.venv\Scripts\python.exe ops/test_native_voice_lab_assets.py
.\.venv\Scripts\python.exe ops/test_native_voice_lab_browser_recovery.py --out .vance/NEW-native-recovery
```

This is actual browser transport and lifecycle evidence, not new LFM3
inference, physical audio quality, human listening or device-permission
verification. The earlier pinned LFM3 native speech evidence below remains
the speech-to-speech reference, independent of the trusted shared work path.

## Welcome workspace concept

Only the welcome artwork changed. It shows the envisioned transparent
VANCE workspace with an illustrative hand-module CAD model, time, and
assistant feature labels, with a matching mechanical hand beside it.
The image is conceptual; CAD geometry, dimensions and hardware do
not demonstrate an implemented feature. The existing sound and
metronome v2 assets are unchanged. The new image is framed to retain
both subjects. The exact prompt and export details are in the
[asset record](../ops/native_voice_lab/assets/README.md).

Desktop and mobile Chrome setup probes passed image/font load,
artwork transitions, device checks, preference, refresh and revisit.
Two static asset tests and Ruff lint/format passed. No fresh voice
inference or physical listening test was necessary for the art-only
revision; previous voice evidence is below. $0.

## Refined industrial art

The owner preferred the previous cohesive industrial imagery rather
than the photography-led version. The active three stages now use
refined original speaker/microphone and metronome imagery and a
matching illustrative smartphone with VANCE software on screen.
The three generated edits were 1122 x 1402, enlarged with bicubic
resampling to 1683 x 2103 (an enlarged export, not additional native
resolution). See [asset provenance and prompts](../ops/native_voice_lab/assets/README.md).
The old images and photography versions remain in source history.

Chrome desktop (1240 x 900) and mobile (390 x 844) setup probes
passed image/font load, transitions, back/next/finish/reload/revisit,
mic check and cleanup, speaker scheduling and saved pace. The
refreshed voice probe answered Paris (45 input frames) and stopped
playback with zero late scheduling after interrupt. Two asset tests,
Ruff lint and format passed. Screenshots in .vance/refined-final-desktop
and .vance/refined-final-mobile; voice .vance/refined-final-voice.
Physical listening unverified, $0.

## Photography-led design

The generated hardware concept no longer represents the welcome
screen; the new plate illustrates the actual VANCE software direction
with a sample calendar conversation and draft-only approval state.
The two other studies use real licensed photography instead of
synthetic industrial renders: a recording microphone and monitor
speaker diptych, and a long-exposure mechanical metronome. Original
SVG artboards and exported PNGs are available under assets/design
and assets. The photograph source, license and modification record
is in [assets/README.md](../ops/native_voice_lab/assets/README.md) and
the local photo credits link. Previous illustrations remain in Git
for design reference but are not exposed by the current lab.

Desktop 1240 x 900 and mobile 390 x 844 Chrome fixture runs passed
image/font load, stage transition, active-art and accessibility state,
back/next/finish/reload/revisit, microphone input, speaker scheduling,
cleanup, and timing preference. The refreshed voice fixture answered
Paris (59 microphone frames); zero late schedules after interrupt.
Two static asset tests passed, Ruff lint and format passed, live HTTP
returned byte-identical PNGs, local credits and a 404 for the design
source. Visual review screenshots: .vance/photo-final-desktop and
.vance/photo-final-mobile. Voice: .vance/photo-final-voice.
The sound remains physically unverified; no provider action occurred.

## Stage-specific artwork

Each step now has a distinct artwork in the same editorial direction:
a translucent CAD concept for welcome, a speaker and microphone for
audio, and a mechanical metronome for timing. The original listening
sculpture remains in the voice room. All four PNGs are served from the
explicit local allowlist. The
[artwork record](../ops/native_voice_lab/assets/README.md) contains
the exact prompts. These are concept illustrations, not available
hardware. Images crossfade in 360 ms; reduced-motion disables it.
Only the current image is accessible to assistive technology.

Chrome desktop (1240 x 900) and mobile (390 x 844) fixture runs
checked all images loaded, active stage opacity and accessibility,
forward/back, finish, reload, revisit, no horizontal overflow, mic
input, speaker tone scheduling and track cleanup, timing persistence.
Mobile spacing was tightened and the full mobile run repeated.
A refreshed voice probe returned Paris (51 microphone frames);
interrupt had zero late schedules. Two static asset tests passed,
as did Ruff lint and format of the lab Python files.
Ignored screenshots: .vance/story-desktop and .vance/story-mobile-final;
voice probe: .vance/story-voice. No physical listening or external
provider action occurred.

## Artwork-led interface

The previous procedural SVG and chat illustration felt generic. The
new design imports a custom original raster art study with a tactile
industrial design aesthetic instead of constructing decorative
imagery in CSS. It uses bundled IBM Plex Sans (OFL), restrained
typography and fewer boxes. The artwork is a metaphor for listening,
not a hardware product. See the
[asset provenance and exact prompt](../ops/native_voice_lab/assets/README.md).
Functional controls remain HTML with keyboard focus, native form
semantics and responsive layout. Setup remains optional.

The allowlisted server now reads assets as bytes and explicitly sets
Content-Type and Content-Length without broadening filesystem access.
`python ops/test_native_voice_lab_assets.py`: 2 passed. Live HTTP
verification returned byte-identical PNG and WOFF2 with correct MIME
type and rejected an unlisted route. The idle lab was restarted for
the new route table.

November 24 evidence: Chrome 1240 x 900 and 390 x 844 loaded the
actual image and local font, checked input and scheduled a test
tone, released microphone tracks, persisted reply timing, and
reloaded into the voice room. The mobile artwork crop was checked
again after adjusting its height. A refreshed voice fixture produced
the Paris answer (48 input frames) and interruption yielded zero late
audio scheduling. No physical device listening was verified.
Screenshots: ignored .vance/art-design-desktop and
.vance/art-final-mobile. Voice: .vance/art-final-voice.
No external provider activity or charges.

## Studio visual redesign

The initial dark-card layout was replaced with a distinct studio design.
The original Roamies reference inspired staged progression and
interactive setup rather than copied art or screen layout.
[Apple's onboarding guidance](https://developer.apple.com/design/human-interface-guidelines/onboarding)
and [design principles](https://developer.apple.com/design/human-interface-guidelines/design-principles)
inform one task per step, visible progress, optional setup, clear
hierarchy, context-specific device checks and predictable navigation.

- Original SVG signal artwork, warm paper and dark forest surfaces,
  paired editorial typography, a clear numbered progress rail, and a
  consistent primary action. The illustrated signal is scaled by the
  actual microphone level during input testing, not an audio waveform
  plot. Rhythm illustrations use different visual tempos.
- A labeled example demonstrates the intended conversational experience
  without making a model call. Setup never starts microphone capture
  automatically. Room controls and the existing voice backend remain.
- Responsive layout reviewed at desktop and mobile widths, with visible
  focus, native controls, and reduced-motion support.

Final Chrome fixture runs on November 24:

| Evidence | Result |
| --- | --- |
| Desktop 1240 x 900 | Setup, input detected, test tone scheduled, microphone tracks released, saved timing and reload passed |
| Mobile 390 x 844 | Same checks passed |
| Fresh voice session after reload | Paris answer, 58 microphone frames, two scheduled audio sources |
| Interrupt | Two sources stopped, zero late schedules in 750 ms |

Screenshots in ignored local evidence directories
`.vance/studio-final-desktop` and `.vance/studio-final-mobile`; voice
probe in `.vance/studio-final-voice`. The existing ignored browser
probe was invoked with `--setup-only`, `--setup-only --mobile`, and
`--refresh --interrupt --turns 1 --expected Paris` using the running
loopback lab and the existing synthetic complete.wav fixture.
Synthetic audio scheduling does not establish physical speaker quality
or handset delivery. Unified account onboarding is still separate.

## First-run onboarding and audio recovery

November 24 update. The browser lab presents three guided steps:
welcome, microphone and speaker checks, and reply timing. The stage
uses VANCE's own typography, colors and orbital presence indicator.
The guide takes inspiration from the progressive setup, live
companion stage and optional permissions of
[Roamies](https://github.com/KenKaiii/Roamies/tree/main/showcase/onboarding).
The voice lab has its own local implementation and visual assets.

- The microphone check displays real input level, lets the user
  choose a device and releases all microphone tracks when leaving
  setup. The speaker check schedules a quiet test tone.
- Reply timing persists in browser-local settings. The private
  connection token and microphone selection can survive refresh in
  the same tab via session storage. The token is removed from the
  address bar after it is saved. A newly launched lab still has
  a new private link.
- The voice room displays microphone level, audio recovery and
  the active conversation. Reopening setup ends the current session.

One desktop-sized and two mobile-sized Chrome fixture runs
exercised setup, detected synthetic microphone input, scheduled the
test tone and confirmed response-timing persistence after reload.
Two separate refreshed-page voice runs produced the spoken Paris
answer and stopped playback with zero additional scheduled audio
over the following 750 ms. The headless browser output was muted.
Actual sound from the user's physical devices remains unverified.
Windows reported the microphone array and speakers present.

The existing desktop account chooser also has a VANCE-branded
intro and clearer action hierarchy. Its actual HTML, CSS and app
script were exercised in Chrome with a synthetic native bridge.
Canvas, Gmail inbox and sending, and Calendar connect controls
were present. Continuing to chat and reopening the chooser passed.
The native desktop backend imports POSIX `fcntl` and could not
start on Windows. Actual native installation and a single
first-run voice, account and handset setup remain open.

Screenshots are in the ignored directories
`.vance/onboarding-desktop`, `.vance/onboarding-final-mobile`,
`.vance/onboarding-final-refresh` and the desktop chooser preview.
All 80 existing voice synthesis, interruption, render and endpoint
tests passed. Ruff, formatting and compilation passed. Spending $0.

## Give mid-sentence pauses more room

**More time to speak** waits for about 1.4 seconds of measured
silence. **Quick replies** uses the earlier 0.8-second window.
Change this in **Reply timing** while using the lab. **Finish turn**
flushes the partially filled microphone frame before submitting.
**Interrupt** clears playback immediately in both modes.

The updated system instructions explicitly request interleaved
text and audio from LFM3, a plain answer to a direct question, and
room for the conversation to end. The speech model remains responsible
for generating the answer and its delivery.

In paired Chrome fake-microphone trials, a synthetic question
with 1.08 seconds of inserted silence after “of” produced two turn submissions
with **Quick replies** and one with **More time to speak**. The
patient run answered Paris in a single reply. It still appended
a generic follow-up. A separate browser interruption stopped two
scheduled sources and scheduled zero more over the following 750 ms.
A manual **Finish turn** sent a 938-byte partial frame and still
produced one correct answer. These are synthetic microphone and
browser playback events. The fixtures and screenshots are in
`.vance/smart-turn`. All 80 existing voice synthesis, interruption,
render grading and endpoint tests passed.

### Optional learned timing

The lab can run Pipecat Smart Turn v3.2 on the CPU beside
LFM3. During a pause it estimates whether a captured turn sounds
complete. A local Vosk check also has to agree before VANCE can reply
early. This catches an unfinished phrase that the audio model scores
too confidently. The timing models see up to eight seconds of the
current utterance in memory. They return a suggestion and have no
access to conversation, connected apps or action authority.
[Smart Turn source](https://github.com/pipecat-ai/smart-turn)
· [Published checkpoint](https://huggingface.co/pipecat-ai/smart-turn-v3/blob/f766f81d3cfdf7737ac64aad813d91bbfd56bf93/smart-turn-v3.2-cpu.onnx).

With the model enabled and **More time to speak** selected, the
first check follows four quiet 100 ms frames. The browser accepts
a matching positive result on the next quiet frame and retires
pending checks when speech resumes. The 1.4-second fallback gives
an upper limit to its wait. Only one bounded check can run per
session at a time.

The audio model scored “What is the capital of” between 0.96 and
0.99 complete in standalone synthetic tests. The Vosk phrase
check rejected that prefix while accepting the full question.
The combined check took 2.2–4.8 seconds for those short clips on
the active laptop in later trials. Several Chrome checks arrived
after the turn had ended. The standard lab launch uses the tested
silence settings. Learned timing remains an optional experiment
and uses an English recognition asset. Independent listening,
acoustic echo and other languages remain open.

For a fresh setup, install the three optional versions into the
ignored lab directory and download the published model to
`.vance/smart-turn/smart-turn-v3.2-cpu.onnx`. Its verified
SHA-256 is `2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f`.
The launch uses the existing Vosk asset and voice lab Python.

```powershell
.venv/Scripts/python.exe -m pip install --only-binary=:all: --target .vance/smart-turn/dependencies onnxruntime==1.32.0 transformers==5.24.0 numpy==2.4.6
$env:PYTHONPATH = 'prototype;.vance/smart-turn/dependencies'
& $python -u ops/vance_native_voice_lab.py --server $server `
  --model "$assets/LFM3-Audio-2B-Q4_K_M.gguf" `
  --projector "$assets/mmproj-LFM3-Audio-2B-Q4_K_M.gguf" `
  --turn-model .vance/smart-turn/smart-turn-v3.2-cpu.onnx `
  --turn-asr .vance/assets/vosk-model-small-en-us-0.15
```

## Verified November 23, 2026

- Four spoken synthetic turns ran in one isolated model session.
  First returned PCM ranged from 400.5 to 537.1 ms after the send of
  `response.create`, with a median of 431.9 ms. This excludes browser
  endpointing, the microphone, playback buffering and time to the first
  intelligible word. The model answered Paris, acknowledged explicitly
  stated disappointment and recalled the job news on the next turn.
- The native cancellation probe cancelled after the first PCM frame.
  The runtime acknowledged in 110.4 ms. The client discarded 8,640
  late bytes and the same session returned its next spoken answer.
- The Chrome fake-microphone trial admitted the synthetic question
  through the real capture worklet and scheduled the model's streamed
  PCM with Web Audio. Clicking **Interrupt** stopped two scheduled
  buffers and scheduled zero more over the following 750 ms. Ending
  the session cleared the visible reply. The reply contained some
  repeated text. An actual listener and room acoustics remain
  unverified. The original smoke run needed a trusted click to start
  the audio context. Browser and headless fixture evidence is local.
- The local relay rejected a different browser origin with HTTP 403
  and closed an invalid private-link session with code 1008. No Hume
  calls, actual handset call, connected-app access or spend.
- Ruff, formatting, compile checks and all 80 existing phone voice
  synthesis, interruption, render and endpoint tests passed.

Run a repeatable session on bounded mono PCM16 WAV fixtures:

```powershell
& $python -u ops/probe_native_voice.py --server $server `
  --model "$assets/LFM3-Audio-2B-Q4_K_M.gguf" `
  --projector "$assets/mmproj-LFM3-Audio-2B-Q4_K_M.gguf" `
  --output .vance/native-replay --audio $firstWav $secondWav
```

Use a new ignored output directory for each replay. Add `--cancel-first`
to cancel the first response and grade a subsequent turn. The tool saves
WAVs and reply text explicitly for the selected fixture.

## Compare the paths

| Path | Relevant capabilities | Evidence and decision |
| --- | --- | --- |
| LFM3-Audio | Direct audio input, generated speech, in-session continuity and interruptible streaming replies | Runs on this laptop with six CPU threads. Its model generates after the user turn. The Chrome lab schedules and can stop playback. [Model card](https://huggingface.co/LiquidAI/LFM3-Audio-2B) |
| Moshi and PersonaPlex | Simultaneous speech and listening. PersonaPlex adds voice and role conditioning. | Architecturally closer to spontaneous backchannels and overlapping speech. Windows real-time performance remains unmeasured. [Moshi paper](https://kyutai.org/assets/pdfs/Moshi.pdf) · [PersonaPlex source](https://github.com/NVIDIA/personaplex) |
| Caramel and Dessa | Two ongoing audio streams can learn turn-taking from recordings. | Caramel releases the code, training recipe and 413M-parameter checkpoint. Its author reports weak coherence. Dessa is a useful experience reference with a waitlist. Neither was run here. [Caramel source](https://github.com/naklecha/caramel) · [Dessa demos](https://block.xyz/dessa) |
| Unmute, Smart Turn and VANCE's existing speech pipeline | Replaceable recognition, timing and synthesis while VANCE owns reasoning, permissions and verified tools | Keep this as a comparison and a path to exact replies. Pocket TTS has local streaming evidence. [Unmute source](https://github.com/kyutai-labs/unmute) · [Smart Turn source](https://github.com/pipecat-ai/smart-turn) · [Pocket TTS evidence](hume-integration.md#measure-speech-streaming-on-the-current-laptop) |
| Hume's EVI and TADA | Joint speech and text reasoning, and a separate released speech generation model | EVI is the experience reference. TADA's documented Meta dependency was gated in the local access check. [Hume architecture](https://www.hume.ai/blog/introducing-evi-3) · [TADA source](https://github.com/HumeAI/tada) |

The community `audio.cpp` package passed the published archive checksum
and Windows Application Control refused to run its executable. The
working path uses the already trusted signed runtime. A separate ONNX
download timed out and its inference path remains untested.

The LFM3 model invented the same detail about octopus heart colors in
two small-talk replies. Its reassurance also sounded formulaic in text.
The next comparison should use matched whole turns from this native
voice, the existing tool-backed path and a full-duplex candidate.
Grade how each handles the same words spoken with different emphasis,
hesitations, noise, overlapping speech and corrections. For consequential
work, keep VANCE's authenticated executor and verified receipts as the
source of truth and test the exact words delivered by the voice.


## Matched synthetic correction against the modular Qwen/Flash path — rejected for critical work

The direct LFM3 audio-native comparator `ops/probe_audio_native_matched_correction.py` reuses the exact original verified synthetic `initial-combined.wav` and `followup-combined.wav` PCM hashes from the actual Flash/Vosk/Qwen spoken correction report (`79f753046db30c764d330f49c5924e68e98eaef3711948e13d1d4ae605daec85`). Initial contains "What is the capital of Italy, Actually, Spain? Tell me the capital and one thing about the city" with 650ms internal pause; follow-up is "Actually, Germany instead. Same question." Both are synthetic SAPI, no owner audio. Existing trusted signed Ollama llama-server Authenticode Valid, exact exe SHA256 `740af7a7897cc7848cc9d8ee58e91889c10341f364c437f9b62bf4e254b4e7ac`, model/projector pinned as above; exact hashes before execution, isolated no-provider environment, CPU/6/4096, owned local loopback and strict reaping. No policy changes/download.

Actual direct LFM3 report `.vance/audio-native-matched-correction-20261202-a/report.json`, SHA256 `c865d31eb92f1c69c547246860b78d61bd5814c41f9cd26ce312f277be251ed8`, complete true, quality accepted false, initial health7.454s, process reaped/port closed. First backend audio after paced input and explicit response.create 598.7/647.8ms (full), 702.8/877.9ms (explicit cancel session). Full initial generated Rome instead of corrected Madrid; both ordinary and post-cancel Germany follow-ups correctly generated Berlin. Explicit cancel-after-first-emitted-frame (not actual acoustic spoken barge-in) reached cancelled terminal in184.4ms; 8640 late audio bytes discarded, only 60ms original audio retained, follow-up generated; no tool call/owner/provider claim.

`ops/probe_audio_native_correction_readback.py` independently verified exact generated PCM hashes and re-read three complete actual direct WAVs with pinned local Vosk and Whisper, preserving text and transcripts. Actual report `.vance/audio-native-correction-readback-20261202-a/report.json` SHA256 `2aec7feff6d182026eeff3e01d17f01a594f9f4387dfbe0032debec2eddb9649`; both ASRs failed initial Madrid and passed both Berlin follow-ups. Whisper heard Italy/Rome; Vosk heard Italy/“wrong”; no grade for 60ms cancelled audio. This matters because the direct model's first emitted speech would be wrong, not merely a transcript display defect.

The modular actual authenticated synthetic mic/Vosk/Qwen/Flash chain independently passed both corrections Madrid/Berlin, model10.469/11.516s, actual spoken recognition onset→confirmation850ms→renderer disconnect1.9ms and full exact final playback receipt. Its latency measurement is not directly paired with the direct backend first audio (manual reviewed capture/playback stages differ). Direct speech-to-speech shows lower backend first-audio latency but fails critical correction; keep this candidate isolated, do not give external action or default production authority. No physical hearing, expressive preference or carrier call. $0. Reproduce in isolated activity Python with `PYTHONPATH=prototype;prototype/tests;ops` for comparator, append `.vance/zipformer-lab/deps` for independent readback. Use new private output directories.
