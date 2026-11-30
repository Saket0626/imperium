# Hume integration record

Reviewed November 16, 2026 (America/Chicago). Preliminary Batch B research;
not evidence of account access, a working adapter or a listening evaluation.
At that checkpoint there had been no Hume request, upload, signup, key
creation or paid setup.

An opt-in protocol/sidecar and phone-audio boundary are now implemented with
synthetic and real loopback WebSocket tests. See [adapter evidence](expression-adapter.md).
The [local voice harness](voice-analysis-lab.md) now feeds that parser from actual
capture frames using non-network synthetic fixtures; live access stays disabled.
This does not close account-access, real-audio or listening-evaluation gates.
The [phone-audio comparison](voice-analysis-lab.md#bandwidth-phone-audio-comparison)
uses the same parser beside Vosk and Windows synthesis. A fresh
opted-in fixture changed speed. Delayed, interrupted or unreliable
analysis retained ordinary delivery.

## Check current access without audio

Hume's historical EVI reference announced that hosted EVI and
text-to-speech access would end November 13, 2026. The old URL now
redirects to Audio Decisions. Hume's current live-audio guidance puts
its analysis beside speech recognition and synthesis. VANCE uses
local Vosk for recognition, with Hume reserved for vocal cues and
structured evaluation. [EVI reference](https://dev.hume.ai/voice/reference/speech-to-speech-evi)
· [Hume's realtime pipeline](https://dev.hume.ai/audio-decisions/docs/realtime).

The standalone `hume-readiness` command checks for
`VANCE_HUME_EXPRESSION_API_KEY` and
`VANCE_HUME_AUDIO_DECISIONS_API_KEY` independently. With
`--check-provider`, it submits one HTTPS metadata GET per configured
product to that product's run-list endpoint. The command requests
one record, reports only the access category and HTTP status, and
omits the key, response body and run metadata. It uses no writable
VANCE store. A successful result proves access to the run list.
Media entitlement, billing, consent and retention remain separate.
[Expression runs](https://dev.hume.ai/expression-measurement/docs/runs)
· [Audio Decisions runs](https://dev.hume.ai/audio-decisions/docs/runs).

```powershell
$env:PYTHONPATH = 'prototype'
.\.venv\Scripts\python.exe -m imperium.pilot.cli hume-readiness --check-provider
```

On November 23 neither named credential was configured. Separately,
both first-party run-list endpoints returned HTTP 401 to an
unauthenticated GET. This confirms the endpoints answered. The
Hume account and media permissions remain unverified. No audio was
transmitted and spending was $0.

November 28 local-only readiness recheck (without `--check-provider`): both
named product credentials still not configured; media access and free-media
eligibility unverified, no audio transmitted and zero provider requests.
No account or billable call attempted.

On the November 29 manual resume, the same local-only command again
reported both products not configured, media access unverified, no audio
transmitted and no verified free-media eligibility. No provider request,
registration, billing or credential change was attempted.

The package passed 81 access, expression, recognition and voice
analysis checks. Lint, formatting and targeted typing passed.

## Reproduce the EVI experience

Hume's first EVI combined streaming prosody analysis with a language
model and expressive synthesis. In EVI 3, a single autoregressive
model processed both audio and text tokens. Its prompt conditioned
the words and vocal delivery, and it could take additional context
from reasoning and search running in parallel. Its turn controls
gave a caller time to think and separated continued speech from a
brief sound during playback. This combination explains what a
standalone voice swap can and cannot reproduce. [EVI launch](https://www.hume.ai/blog/introducing-hume-evi-api)
· [EVI 3 architecture](https://www.hume.ai/blog/introducing-evi-3)
· [EVI turn detection](https://dev.hume.ai/voice/docs/speech-to-speech-evi/configuration/turn-detection).

VANCE can use the same architectural split between a responsive
voice path and asynchronous work. Stream speech early, keep listening
during playback, stop on a verified interruption, and speak new
work results only when the shared executor has evidence. The voice
path can adjust pacing and phrasing. The shared authenticated thread
still owns context, exact approvals and provider effects. Expression
Measurement is an optional timing input. Accuracy on names and
numbers, recovery after an interruption, and listener comfort are
separate acceptance measures.

Hume released TADA, a separate speech model that aligns each text
token with its corresponding audio representation. It is a local
synthesis candidate. The released TADA setup requires access to Meta
Llama 3.2 on Hugging Face. Anonymous metadata showed that Hume's
TADA-1B checkpoints are public and Meta's base model is manually
gated. An unauthenticated request for the base config returned 401.
The 1B Hume checkpoint is 3.92 GB on its own. Local latency, quality
and memory with the codec remain unmeasured. [TADA paper](https://arxiv.org/abs/2602.23068)
· [Hume setup](https://github.com/HumeAI/tada)
· [TADA-1B files](https://huggingface.co/HumeAI/tada-1b/tree/main)
· [Meta model access](https://huggingface.co/meta-llama/Llama-3.2-1B).

Kyutai's Moshi models both sides of a conversation as concurrent
audio streams. NVIDIA's PersonaPlex extends it with voice and persona
conditioning. This is the closer architecture for testing simultaneous
listening and speaking. Published real-time measurements depend on
their test hardware. This Windows laptop has Intel UHD Graphics and
about 16 GB of system memory. Full-duplex inference on this machine
remains unmeasured. [Moshi paper](https://kyutai.org/assets/pdfs/Moshi.pdf)
· [PersonaPlex architecture](https://research.nvidia.com/labs/adlr/personaplex/).

### Measure speech streaming on the current laptop

On November 23, the official Kyutai Pocket TTS Windows release
`v4.0.1` (binary reports `3.3.0`) ran on this CPU in an isolated
loopback process. The release archive matched GitHub's published
SHA-256 `98753041f2e65744b989776f87bccb93f1f574a08afe1890c5427ec94cd6309c`.
The runtime used the public non-cloning English weights at
`a7056f505a4a8ca72d8b5fb1440071d6f1a35739`, tokenizer at
`00eac05ed3d16bdc3f6b5d598874019c34a89214` and the published
`george` voice embedding at `a3055dcb533cf2ec90458008a01e7cef550bae2a`.
All were read from local files for the measured run. The WAVs
and timing records are in `.vance/pocket-tts-v4.0.1/loopback`.
[Release](https://github.com/kyutai-labs/pocket-tts/releases/tag/v4.0.1)
· [Public non-cloning weights](https://huggingface.co/kyutai/pocket-tts-without-voice-cloning)
· [Streaming server](https://github.com/kyutai-labs/pocket-tts/blob/v4.0.1/rust/src/server.rs).

| Fixture | First PCM median / p95 | First signal median / p95 | Full render median / p95 | Runs |
| --- | ---: | ---: | ---: | ---: |
| Clock | 79 / 153 ms | 187 / 246 ms | 592 / 697 ms | 5 |
| Calendar | 113 / 135 ms | 226 / 341 ms | 1,070 / 1,247 ms | 5 |

Time starts at the loopback request with the model and voice warm.
First PCM excludes the WAV header. First signal is the receipt
of PCM with absolute amplitude at least 300 on the signed 16-bit
scale. Neither marker measures a complete word or sound heard by
a caller. With five runs the nearest-rank p95 is the maximum.
The saved WAVs contain the decoded result of 8 kHz μ-law conversion.
After resampling them for Vosk, the recognizer recovered twelve
o'clock in all five clock clips, and Thursday, noon and two thirty
in all five Calendar clips. It recovered Joe in three Calendar
clips and heard “job” or “go” in the other two. The test cannot
attribute those errors to synthesis, phone filtering or recognition.
No listener ratings, real mic, carrier call, Hume media or spend.

For replay, unpack the verified Windows archive in an ignored
directory. A synthetic `generate --voice george` invocation prepares
the public assets in a private `HF_HOME`. Copy the
[pinned English config](https://github.com/kyutai-labs/pocket-tts/blob/v4.0.1/pocket_tts/config/english.yaml)
and replace both weight paths and the tokenizer path with their
local absolute file paths. Pass the local embedding to the probe.
The probe binds an isolated server to loopback and stops its child
when the run ends.

```powershell
.venv/Scripts/python.exe ops/probe_pocket_voice.py --exe $pocketExe --config $localEnglishConfig --voice $localGeorgeEmbedding --output .vance/pocket-tts-replay
```

The probe passed Ruff, formatting and compile checks. All 80 existing
phone synthesis, interruption, render grading and endpoint tests passed.

Next, compare Pocket and Kokoro in the same signed phone harness.
Measure first intelligible word and cancellation with audio queued.
Use matched listening clips to decide whether the voice earns a pilot
trial. The standalone PCM measurements do not meet phone acceptance.

## Evaluate a local neural voice

The isolated Windows test used the published Sherpa-ONNX Kokoro
English bundle with runtime `1.12.40`, NumPy `2.4.6` and four CPU
threads. It rendered the same synthetic calendar reply with Emma,
George and Michael. The existing SAPI renderer used Microsoft David
for the comparison. The WAV files and metrics are in
`.vance/voice-upgrade-preview`. Neither a live call nor provider
audio was involved. [Kokoro model package and voice IDs](https://github.com/k2-fsa/sherpa-onnx/blob/master/c-api-examples/kokoro-tts-en-c-api.c).

| Voice | First synthesis callback | WAV completion | Clip length |
| --- | ---: | ---: | ---: |
| SAPI David | Unmeasured | 57 ms | 6.82 s |
| Kokoro Emma | 1.45 s | 2.06 s | 5.33 s |
| Kokoro George | 1.13 s | 1.80 s | 5.97 s |
| Kokoro Michael | 1.16 s | 1.89 s | 5.75 s |

One sample per voice. The neural model loaded in 0.97 s in that
process. Each clip was converted to phone-grade 8 kHz μ-law and
decoded by the existing Vosk model. Vosk recovered Thursday, noon,
two thirty and Joe in all four clips. This is a basic intelligibility
check. The samples allow a direct listening comparison, while the
faster first-audio target and interruptible phone playback remain open.
No voice setting or synthesis backend was changed in the owner runtime.

```powershell
.\.vance\kokoro-voice-env\Scripts\python.exe .vance/render-kokoro-preview.py
```

### Play neural speech through the signed phone loopback

The isolated probe plugs Kokoro George into the existing phone
synthesizer contract. The packaged runtime still handles authenticated
intake, local Vosk, endpointing, audio conversion, playback pacing and
interruption. SAPI is the comparison. Both arms receive the same
synthetic caller bytes within each pair. The probe alternates the
renderer order on the second repetition. The only changed renderer
is in the probe.

| Marker | SAPI median / p95 | Kokoro George median / p95 | Observations per arm |
| --- | ---: | ---: | ---: |
| First received packet | 805 / 823 ms | 1,751 / 1,756 ms | 2 |
| Packet at verified speech onset | 907 / 917 ms | 1,805 / 1,807 ms | 2 |
| Packet with first complete word | 1,118 / 1,120 ms | 1,962 / 1,975 ms | 2 |
| Correction onset to clear | 805 / 821 ms | 829 / 841 ms | 2 |

The clock markers use the estimated end of the caller's speech.
All four clock replies decoded the exact opening and matched the
synthesized phone bytes. Both renderers cleared both intentional
corrections and kept playing through both brief backchannels. A
separate cancellation during active Kokoro generation returned no
audio. Its call took 1,229 ms to unwind, then the next render
succeeded. The complete-word and interruption results remain beyond
the initial targets. These results describe the software loopback.
They leave heard phone playback and human voice preference open.

The initial run stopped before the complete neural reply arrived in
the existing 3.6-second observation window. The final probe observes
both arms for 6.5 seconds and records failed transfers before exiting.
The owner voice stays on its existing renderer. The next neural test
should measure sending the first generated chunk before completion
and check how quickly an interrupted worker releases the turn.

```powershell
$wheel = (Get-Item .vance/wheels/hume-readiness/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$neural = (Get-Item .vance/kokoro-voice-env/Lib/site-packages).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops;$neural"
$python = './.vance/activity-env/Scripts/python.exe'
& $python -u ops/probe_neural_phone_voice.py --model .vance/assets/vosk-model-small-en-us-0.15 --assets .vance/kokoro-voice-assets/kokoro-en-v0_19 --waveforms .vance/interruption-baseline-waveforms.json --output .vance/NEW-neural-phone
& $python -m unittest -q test_pilot_windows_phone_synth test_pilot_voice_interruption test_pilot_render_grade test_pilot_voice_endpoint
```

The report and verified phone-format WAVs are in
`.vance/kokoro-phone-paired-2`. All 80 related packaged tests
passed. The probe passed lint, formatting, typing and compilation.
It made no live calls or Hume requests and spent $0.

## Product and access boundaries

| Product | Intended VANCE use | Current local evidence |
| --- | --- | --- |
| EVI | Historical conversational experience reference | Old voice changelog URL now redirects to Audio Decisions. No usable EVI access verified; do not build a new dependency on it. |
| Expression Measurement | Optional side-channel vocal cues | No Hume configuration, credential environment name or protected credential file found in this project. Account/organization entitlement remains unknown. |
| Audio Decisions | Optional structured evaluation of recorded synthetic/consented clips | Credentials, entitlement, trial balance and payment eligibility independently unknown. |

Current APIs use `api.cloud.hume.ai` and keys issued in `cloud.hume.ai`.
Expression Measurement explicitly rejects legacy `app.hume.ai` keys; successful
authentication does not establish endpoint entitlement. Keep provider keys server
side and track the two products separately. [Expression authentication](https://dev.hume.ai/expression-measurement/docs/authentication),
[Audio Decisions authentication](https://dev.hume.ai/audio-decisions/docs/authentication).

Use the dated historical notice as evidence for EVI's retirement.
Verify retention and deletion separately for the current products.

## Published transport, billing and limits

Expression audio realtime uses `wss://api.cloud.hume.ai/v1/expression/audio/realtime`.
Input is headerless mono signed little-endian 16-bit PCM at 16 kHz, typically
about 100 ms per frame. The adapter must decode phone μ-law and resample from
8 kHz while preserving the sample/time mapping. Configure before the first frame;
updates replace settings. Reconnect creates a new session with restarted IDs and
times. [Protocol and calling rules](https://dev.hume.ai/expression-measurement/docs/for-coding-agents).

The default measurement interval is 3 seconds, configurable to 3–10 seconds;
windows cover up to 10 seconds. Media may flow no faster than realtime, frames
are at most 320 KB, idle sessions close after 30 seconds, and the organization
limit is 600 requests/minute. These delays make cues unsuitable for blocking turn
completion or detecting an immediate interruption. That is a VANCE design
inference from the published limits. [Expression limits](https://dev.hume.ai/expression-measurement/docs/limits).

Expression usage bills submitted media duration, including silence, with a
10-second minimum for a billed run. Its reviewed billing page does not state a
dollar rate: account-specific price/free allowance remains unresolved.
[Expression billing](https://dev.hume.ai/expression-measurement/docs/billing).

A November 19 documentation recheck confirmed the 10-second measurement-window
limit and the distinction between expression and recording-quality attributes.
VANCE uses high overlap, crowd, noise or unintelligibility scores only to keep
delivery at the user's normal settings. The local cutoff of 0.85 is a lab
heuristic. The published scores describe estimated attribute intensity.
[Audio measurements](https://dev.hume.ai/expression-measurement/docs/audio/measurements),
[measurement scores](https://dev.hume.ai/expression-measurement/docs/scores).

Audio Decisions returns structured probability/score/span answers, not a transcript
or conversational reply. Its current limits allow one MP3/WAV, 1 second–5 minutes,
25 MB, up to 20 ordinary questions plus five span questions, and 600 requests/minute.
[Overview](https://dev.hume.ai/audio-decisions/docs/overview),
[limits](https://dev.hume.ai/audio-decisions/docs/limits).
The published price is $0.47/million input tokens; access grants a one-time
million-token trial credit. The same billing page says requests without a payment
method receive 402. A trial-credit announcement therefore does not prove this
owner has a usable $0 path. Do not add a payment method or activate billing.
[Audio Decisions billing](https://dev.hume.ai/audio-decisions/docs/billing).

## Data handling gate and implementation direction

The 2023 API policy says submitted customer data is not used for training, but
does not establish current product-specific retention/deletion for this account.
Current run documentation describes stored metadata/request records and media
recording fields. Neither proves a tested deletion procedure or retention period.
Resolve those points before transmitting real audio; do not rely on old EVI
privacy controls or consumer Playground terms. [API policy](https://www.hume.ai/api-data-usage-policy),
[Expression runs](https://dev.hume.ai/expression-measurement/docs/runs),
[Audio Decisions runs](https://dev.hume.ai/audio-decisions/docs/runs).

Start with synthetic fixture transport behind opt-in settings. Bound queues; bind
results to provider session, speaker, turn, generation and audio window. Discard
expired/interrupted/reconnected results without delaying speech. Keep raw audio
and scores out of routine logs and durable memory. Only reversible cadence or
neutral check-in adjustments are permitted; explicit owner instructions win.
Cues never grant action authority or establish feelings, identity, consent,
urgency or a clinical condition. Preserve fully usable operation without Hume.

Live gate: verified product entitlement and credential, verified $0 eligibility,
approved audio/consent, and documented account retention/deletion. Until then,
finish adapter, resampling/alignment, failure fixtures and blinded evaluation
materials locally. Account inspection remains outstanding, not a completed gate.


Current local-only `python -m imperium.pilot.cli hume-readiness` recheck: Expression Measurement and Audio Decisions independently not configured, media access unverified, no audio transmitted and free media eligibility unverified. No provider metadata request or consent attempted.


## Protected local product readiness and setup boundary

New Start Menu **VANCE - Hume readiness** (verified actual target) invokes `ops/vance-hume-readiness.ps1 -Interactive`. It checks the two separately named existing Windows CurrentUser DPAPI protected credentials outside the checkout and displays only local status categories. `-PlanOnly` checks presence without decryption/child/network. Normal local check decrypts only the selected fixed existing protected names, never silently uses ambient env keys, starts a stripped-environment existing Python child with exactly `hume-readiness` (no `--check-provider`), and renders only the closed sanitized categories. No provider call, audio, free-media or entitlement claim, no creation of a secret/account. Three actual synthetic DPAPI launcher tests plus four existing canonical readiness tests passed (7/7). Actual owner local plan and local check independently show both protected references absent, both not configured, `provider_requests=0`, `audio_transmitted=false`, `free_media_verified=false`, spend0.

If the owner later obtains eligible product-specific keys under independently confirmed $0 terms, use the existing protected secret helper's secure local prompt rather than chat or a command-line literal:

```powershell
.\ops\vance-provider-secrets.ps1 -Name VANCE_HUME_EXPRESSION_API_KEY
.\ops\vance-provider-secrets.ps1 -Name VANCE_HUME_AUDIO_DECISIONS_API_KEY
.\ops\vance-hume-readiness.ps1
```

These are separate local references, not proof of a key's product access. Existing environment-only readiness CLI remains available separately. The new protected command intentionally performs no remote check; account-specific entitlement, $0 access, explicit consent, data retention/deletion and live media verification remain separate gates. Do not obtain or forward a real token just to fill a connection tile; no real Hume access/consent occurred. Default voice, existing fixture analysis and independent local operation unchanged.
