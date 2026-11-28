# Isolated local Kokoro producer trial

The current expressive Pocket path has verified exact playback and
interruption semantics, but repeated producer stalls. In the matched
muted Studio study, the default and optional int8 paths still rendered the
same long synthetic reply with 3.280 and 2.261 seconds of underrun,
respectively. Frame timing drift between the native adapter and browser
was small compared with producer starvation. See the
[Pocket measurement and rejected buffering candidate](pocket-speech-smoothness-study.md).

Earlier local Sherpa-ONNX Kokoro English tests reported about 1.1 seconds
to the first George callback and 1.8 seconds to complete a roughly
6-second clip. The signed software phone probe used buffered whole
results and showed a separate native cancellation unwind of 1.229
seconds. See [earlier local voice evidence](hume-integration.md).
These are small samples and do not establish a streaming Studio path or
human conversational quality.

## Scope

The lab-only Kokoro renderer is separate from the existing Pocket
renderer, stock catalog, owner settings, voice transport and work
executor. It uses a fixed synthetic English voice (Kokoro George,
speaker ID 9), not Pocket Alba and not the saved owner's chosen stock
voice. Do not infer voice quality, identity or compare preferences
from a speed difference between these distinct voices.

The existing SDK environment (Sherpa-ONNX 1.12.40, NumPy 2.4.6, installed
English v0.19 assets) is reused from its verified local path, with
4 CPU threads and no downloads. The probe records installed artifact
digests, model load, native callback timings and sample counts, and
bounded 24 kHz PCM16LE frame delivery. It keeps no raw audio, transcript,
or provider data. Optional Vosk word-error evaluation uses only short
bounded synthetic samples in memory after native rendering has ended.

## Adapter and cancellation contract

`ops/kokoro_trial_renderer.py` is an isolated compatible PCM producer,
not a new production backend. Its caller selects the exact sealed
text range; the engine never receives model/tool authority. The adapter
validates 24 kHz aligned finite samples, enforces the same 180-character /
20-second PCM bounds and 4096-byte frames, and holds a bounded two-frame
queue. It validates the count and PCM digest of the native final return
against the ordered callback output before releasing a successful
terminal marker. A malformed or mismatched callback/result may not
produce a terminal completion acknowledgement. There is no retry as a
different voice.

Stopping the consumer immediately retires its delivery. A native worker
may still be unwinding (e.g., before the first sentence-boundary
callback); its exclusive slot is held until it actually returns.
Measure consumer cancellation separately from native worker release.
No overlapping retry is allowed. This does not imply that stopped
playback stops authorized work. The optional browser arm uses the
existing authenticated exact-range media stream and worklet; it does not
subclass Pocket or impersonate a Pocket stock voice.

Seven synthetic contract tests establish exact sample order/terminal
parity, bounded frame size, rejection of mismatches/invalid PCM without
completion, cancellation before first callback with the worker still
busy, cancellation after first frame with late queued samples discarded,
replacement recovery, sample-rate rejection, and consistent PCM
quantization between native float arrays and Python float vectors.
The contract fixtures use a fake native engine plus a numerical
conversion check; they do not demonstrate actual model timing or
listener experience.

```powershell
.\.venv\Scripts\python.exe ops/test_kokoro_trial_renderer.py
.\.venv\Scripts\python.exe ops/probe_kokoro_smoothness.py --out .vance/kokoro-smoothness-direct-NEW --rounds 2 --vosk
```

The direct trial uses the exact short/long literals from the Pocket
producer study, alternating their order in two rounds with one excluded
warmup. For each native request record first callback, first yielded
PCM, complete duration, valid sample count/peak, callback-return parity,
frame arrival gaps, and both audio-to-total-wall and sustained-after-
first-frame ratios. The latter can be misleadingly high if the engine
generates most/all of a sentence before calling back: explicitly record
the first callback's fraction of total samples. A fast handoff is not
evidence of streaming native generation before full text synthesis.

The direct probe also attempts a stop before the first callback and
another after first yielded frame, checks that retired delivery has
no terminal acknowledgement, observes actual exclusive-slot release,
and runs a fresh replacement after each. Release-observation time is an
upper bound, not acoustic stop latency.

If direct performance and exact completion pass, the optional
coordinated browser arm uses one matched short/long case and a repeat
interrupted during playback:

```powershell
.\.venv\Scripts\python.exe ops/probe_kokoro_smoothness.py --out .vance/kokoro-smoothness-browser-NEW --rounds 1 --browser
```

It compares native callback/consumer timing, actual muted wire/posted/
worklet sample parity, first rendered signal, drain, underrun and
persisted exact played receipt, then stops the repeated long reply
without altering the original durable turn. The owned browser/job
must strictly close. This is software playback evidence, not a
physical listener or production acceptance.

## Decision gate

Do not enable or promote Kokoro by default. To justify a distinct
local listening experiment, it must reliably produce the exact sample
sequence with no fabricated completion, no overlapping native work,
no stale playback after Stop, meaningful improvement in underflow/
drain compared with Pocket, bounded first-PCM latency, and a reasonable
replacement delay. A word-error screen and matched human listening
test investigate whether its different voice is worth selecting;
neither synthetic timing nor apparent expressivity establishes comfort.
The prior 1.229-second native cancellation unwind is a specific gap to
measure, not to erase with a faster browser Stop acknowledgement.

## Actual direct result: reject this engine for now (2026-11-28)

The first native experiment exited with an exact PCM-digest mismatch on
its warmup, after the sample count and rate had passed. Preserve the
original private evidence:
`.vance/kokoro-smoothness-direct-20261128/partial-report.json`.
This was diagnosed as an adapter quantization defect, rather than
weakening the terminal check. The pinned
[Kokoro implementation](https://github.com/k2-fsa/sherpa-onnx/blob/v1.12.40/sherpa-onnx/csrc/offline-tts-kokoro-impl.h)
accumulates each generated batch into the same returned sample vector;
its [Python binding](https://github.com/k2-fsa/sherpa-onnx/blob/v1.12.40/sherpa-onnx/python/csrc/offline-tts.cc)
converts callback samples to float32 arrays but exposes the return
vector as Python floats. NumPy's inferred precision differed on the
same original float values. The genuine numerical counterexample
`0.42281869053840637` converted to PCM 13854 in float32 and 13855
in inferred float64. Canonicalizing both inputs to float32 preserves
strict byte digest and count equality. A focused regression verifies
this; failed trials now also retain metadata-only renderer records.

One coordinated rerun used the same installed artifacts and two
rounds, retaining all four exact complete native records in
`.vance/kokoro-smoothness-direct-canonical-20261128/partial-report.json`.
It ended nonzero at a separate cancellation gate, so this remains a
partial report rather than a successful study. Model load was 919 ms,
and all four measured utterances passed callback/return PCM parity.

| Literal / round | First callback ms | First PCM ms | Audio ms | Total wall ms | Audio / total wall | First callback fraction |
|---|---:|---:|---:|---:|---:|---:|
| Short 1 | 697 | 701 | 2474 | 704 | 3.514× | 100% |
| Long 1 | 16227 | 16283 | 8180 | 16350 | 0.500× | 100% |
| Long 2 | 18352 | 18452 | 8180 | 18542 | 0.441× | 100% |
| Short 2 | 6244 | 6273 | 2470 | 6297 | 0.392× | 100% |

The entire utterance was available in the first native callback in all
four measurements. This is sentence-level buffered generation, not
low-latency streaming synthesis within a sentence, despite fast
callback-to-PCM handoff. Both long utterances were slower than real time
even before playback; onset was much slower than the existing measured
Pocket path. The second short utterance was also slow. The small
sequential sample does not identify the cause of host/native variability,
but it conclusively fails the observed readiness/latency gate on this
host.

During the pre-first cancellation, the consumer retired with no
callback, exposed frame or terminal completion. Its metadata recorded
consumer exit 85 ms from request start (not a separately validated
cancel-to-return time). The native worker was still in generation and
did **not** release its exclusive slot within the five-second observation
bound. It was recorded as busy; no replacement generation was started.
The owning Python/native process then exited nonzero. Process exit is
not cooperative native unwind. The after-first native stop, replacement
recovery, Vosk check and muted browser arm were not reached, and none is
claimed as passing. No raw audio or transcripts are retained.

**Decision:** reject Kokoro as the current low-latency alternate. It
does not justify a browser repeat or user-facing configuration; no
further repeated native attempts or automatic substitution. Keep Pocket
and its separate explicit int8 trial unchanged. Prior faster samples
are still valid historical observations, not evidence that this more
demanding exact paired test passed. No runtime, voice defaults, user
data, provider access or cost changed.
