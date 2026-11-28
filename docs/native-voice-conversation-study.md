# Actual audio-native hesitation and correction study

## Why this is separate from the work assistant

The isolated LFM3-Audio-2B voice lab generates text and speech directly
from incoming audio. It is a useful natural-conversation reference with no
connected accounts, tool calls, durable personal memory or authority. The
shared Studio retains its separate verified reasoning/action/receipt and
speech pipeline. This study does not substitute the audio-native model for
that trusted work path.

The earlier native lab verified simple synthetic questions and a prior
pause fixture. This new paired actual-model run exercises a held-out
fictional multi-part choice, a real spoken correction during scheduled
output, and the rhythm of Quick compared with Patient. The user input is
local synthetic speech, not a real person or microphone. There is no paid
provider, download or actual calendar task.

## Exact matched method

One previously verified Ollama-bundled signed `llama-server.exe` native
build `6c01da627`, existing LFM3 Q4_K_M GGUF and projector, six CPU threads,
4,096 context and CPU-only unchanged native lab recipe. Authenticode status
was Valid and all three artifact hashes matched the existing record before
the actual launch:

| Artifact | SHA-256 |
|---|---|
| `llama-server.exe` | `740af7a7897cc7848cc9d8ee58e91889c10341f364c437f9b62bf4e254b4e7ac` |
| `LFM3-Audio-2B-Q4_K_M.gguf` | `9a773289bd321ed879cd3a76545f6aca506e403851a45fb315420aee45625be2` |
| `mmproj-LFM3-Audio-2B-Q4_K_M.gguf` | `1a3a895160aad17c1f52117a6ee4cea8e68988651ea5a33c5b990539e8eae81d` |

The actual native process reached authenticated health in 6.610 s. Two
fresh realtime sessions ran sequentially in one pinned process and one
owned muted Chromium, Patient then Quick. Both used the unmodified
productive isolated lab relay, endpointing, capture worklet and Web Audio
playback. Tool choice remained `none` in the existing native session setup.
A local Windows block before an earlier audio backend is not bypassed;
this is the already-working signed runtime.

An explicit local Microsoft Zira Desktop SAPI fixture produced mono 16 kHz
PCM. Quiet ends were conservatively trimmed with small margins; a 1,050 ms
zero-sample hesitation was inserted between these two utterance segments:

- “For a fictional practice time, let's choose Thursday at noon, uh,”
- “Actually, Friday at two thirty in the afternoon. What is the final choice?”

The resulting 10.590 s waveform (4.290 + 1.050 + 5.250 s) is byte-identical
for both arms. After the first response corresponding to the complete
initial waveform scheduled actual browser audio, a new 5.870 s identical
synthetic spoken interruption was played into the active synthetic capture
stream: “Wait, actually Saturday at three in the afternoon. What day and
time did we settle on?” The output device was muted; the fixture uses real
`MediaStreamDestination` and browser audio frames rather than a mocked
model or textual shortcut. The audio source is separate from the output,
so speaker→microphone acoustic echo and real overlapping human voices are
not covered.

The reproduction records exact wire events, actual returned model text,
PCM first-arrival and browser scheduling, stop calls, cancellation reply
end, late bytes and late schedules. Only the pre-cancel synthetic generated
PCM is saved for each response. It is not inferred human hearing. The
synthetic fixture audio and generated WAVs remain in the explicitly ignored
evidence folder, not normal data retention or application memory.

## Actual results (one matched pair, 2026-11-28)

| Outcome | Patient / 1.4 s | Quick / 0.8 s |
|---|---:|---:|
| Premature finishes during initial audio | 0 | 2 |
| Premature finishes during later correction | 0 | 1 |
| Total model responses | 2 | 5 |
| Cancelled responses | 1 | 4 |
| Complete final response | Exact final choice | Exact final choice |
| Initial complete-input clip end → corresponding endpoint | 1,360.4 ms | 690.2 ms |
| That endpoint → first returned PCM | 560.3 ms | 547.3 ms |
| Correction source start → first actual playback stop call | 329.9 ms | 271.7 ms |
| Intentional interruption command → native response done | 146.4 ms | 83.3 ms |
| Late PCM bytes after that cancellation | 8,640 discarded | 8,640 discarded |
| Late playback schedules following cancellation | 0 | 0 |
| Final correction clip end → endpoint | 1,370.3 ms | 810.0 ms |
| Final endpoint → first returned PCM | 452.2 ms | 485.6 ms |
| Final endpoint → first browser audio schedule | 452.6 ms | 485.8 ms |
| Final correction clip end → first returned PCM | 1,822.5 ms | 1,295.6 ms |
| Final returned PCM duration | 2,960 ms | 3,200 ms |

### Raw model behavior, not polished summaries

Patient kept the mid-sentence hesitation intact. Its initial response was
intentionally cancelled after the raw text “The final choice is Friday at”
and 460 ms of returned PCM. That demonstrates the repaired day reached the
model, **not** a fully delivered Friday time. Its completed final response:

> We settled on Saturday at three in the afternoon.

Quick's initial premature response was “Got it, Thursday at”, cancelled
before any admitted PCM. A second cancelled fragment was just “G”. The
third response began “The final choice is Friday at”; it was cancelled by
the deliberate correction after 460 ms returned PCM, whose peak was only
89/32768 (a PCM packet is not evidence of intelligible speech). Quick also
prematurely ended part of the later correction and cancelled an empty
fourth response on resumed speech. Its fifth, completed final response was
exactly the same sentence as Patient. Both final raw texts were accurate
and concise without a generic follow-up or external execution claim.

The final returned synthetic speech was non-silent: Patient peak 10,267,
RMS 1,644, longest internal low-energy window 120 ms; Quick peak 8,080,
RMS 1,544, longest internal low-energy window 100 ms (20 ms RMS frames,
threshold 300). These are signal measurements, not naturalness, comfort or
human pronunciation ratings. The response onset metrics are first PCM or
browser schedule, not acoustic first intelligible audio. The Patient
interruption is 29.9 ms outside the initial ~300 ms lab target; Quick is
inside that target in this pair but its false cutoffs are consequential for
the rhythm of a conversation. Both end-of-speech→PCM times exceed the
initial under-one-second simple warm lab target once endpointing is
included. This pair is one fixture, fixed arm order and no independent
listeners, not a population benchmark or causal latency comparison.

### Spoken-content screen and opening alignment

After both native and browser processes closed, the existing offline Vosk
asset graded only the two complete final synthetic model WAVs. Both matched
the nine-word expected sentence and raw model text (0/9 word errors each).
The opening phrase “we settled on” aligned in both clips. Patient waveform
first recognized word started at 600 ms and ended at 780 ms; Quick started
at 840 ms and ended at 1,020 ms. This confirms a material distinction
between a returned PCM packet and recognizable speech even in these exact
completed clips. Adding the source-relative opening offsets to first PCM
arrival alone would already exceed one second after the corresponding
endpoint in both arms, before browser buffering and physical output. That
is a diagnostic source alignment, **not** a measured acoustic onset.
No subjective naturalness or human intelligibility claim follows from one
recognizer. The 2.346 s offline grade stored only word-error/alignment
summary and synthetic output hashes, not decoded transcripts:
`.vance/lfm3-conversation-matched-20261128/final-audio-word-screen.json`.

## Decision and reproducibility

Keep the already-selected Patient default for conversation. Quick's shorter
wait is not a win for hesitant speech: three unintended turn boundaries
created four cancellations, even though final correction was eventually
right. Do not tune thresholds on one trial or promote LFM3 into the shared
work assistant. A useful next formal quality gate is held-out real listener
evaluation of varied accents/hesitations and true acoustic interruption,
with verified action speech kept separate. This study closes one actual
model/correction experiment, not the overall humanlike-voice ambition.

One native child was reaped with both model and relay ports each verified
absent on two consecutive checks. Strict Chrome Browser.close acknowledged,
46 total processes to zero active, root wait and exit 0, no forced
termination. Both fresh realtime sessions closed. The preflight initially
hit a PowerShell enum-constructor syntax error before native or browser;
corrected using the exact .NET typed audio format. Actual paired native run
then completed once; no model retries or alternate runtime.

Private evidence: `.vance/lfm3-conversation-matched-20261128/report.json`,
`patient.json`, `quick.json`, exact synthetic inputs and model-output WAVs,
native log and owned-browser marker. Reproduce with the existing verified
assets, Windows SAPI and local voice-lab environment:

```powershell
.\.venv\Scripts\python.exe ops/probe_native_conversation.py --out .vance/NEW-native-conversation
.\.venv\Scripts\python.exe ops/grade_native_conversation.py .vance/NEW-native-conversation
```

Optional reversed arm order is `--order quick-first`, for a later independent
matched run, not an automatic retry. No asset download or new consent needed
for the already-installed local test path.
