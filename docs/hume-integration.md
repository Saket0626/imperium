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

The package passed 81 access, expression, recognition and voice
analysis checks. Lint, formatting and targeted typing passed.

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
