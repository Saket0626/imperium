# Local speech smoothness: producer versus buffering

## Why this study exists

The exact selected Alba stock voice completed the original and repeated native
utterances in the muted browser repeat gate, but had **5.699 s and 13.317 s of
underrun**, respectively. Its first rendered signals were at 652 and 3198 ms.
An exact final media receipt does not mean that the voice sounded continuous.
See [repeat media evidence](studio-pocket-repeat-media.md).

This study separates the native renderer's ability to supply samples from
downstream playback. It does not change the selected stock voice, model
instructions, existing review/receipt semantics, or production worklet.

## Reproduce the producer study

From the repository, use the existing venv and pinned, verified offline model,
binary and Alba stock asset; this probe never installs/downloads anything.

```powershell
.\.venv\Scripts\python.exe ops/probe_pocket_smoothness.py --out .vance/pocket-smoothness-direct-REPEAT --direct-only --rounds 2 --vosk
```

One native process is active at a time. Default/no flag versus the locally
supported `--quantize` int8 mode uses the same pinned Pocket executable, local
config, voice and exact synthetic literals. One short warmup is excluded
from each mode's data. Two rounds reverse the short/long order; mode order
was default then int8. The script supports reversed mode order for a later
counterbalanced repeat. The direct consumer reads every aligned 24 kHz
PCM16 frame as soon as the existing production adapter yields it; no browser
or local inference model runs. The adapter measures first frame, frame
timestamps and sizes, sample count, peak, malformed-frame count, elapsed
time and frame-gap summary. Sustained ratio excludes first-PCM wait and
first-frame duration: remaining audio duration divided by last-to-first
frame wall time. A ratio below one cannot keep up with playback. The direct
measurement includes the loopback HTTP/adapter path but not browser transport
or audio playback. It is not an internal native-kernel profile.

### Actual direct result (2026-11-28)

Private evidence: `.vance/pocket-smoothness-direct-20261128/report.json`.
Both exact owned child processes exited and their ports closed. Eight
utterances completed with valid, non-silent PCM; no provider calls, spending,
microphone, speech recording, or physical listener. Optional Vosk grading
occurred only after both synthesis processes exited, with the synthetic PCM
bounded in memory; it was discarded and transcripts were not retained.

| Mode | Literal / round | Audio ms | First PCM ms | Producer wall ms | Sustained audio/wall | Max interframe gap ms |
|---|---|---:|---:|---:|---:|---:|
| Default | Short 1 | 2360 | 206 | 678 | 4.837× | 80 |
| Default | Long 1 | 7720 | 264 | 9531 | 0.825× | 4650 |
| Default | Long 2 | 7800 | 1257 | 20378 | 0.404× | 1033 |
| Default | Short 2 | 2440 | 715 | 5622 | 0.481× | 730 |
| Int8 | Short 1 | 2360 | 122 | 553 | 5.301× | 153 |
| Int8 | Long 1 | 7720 | 204 | 6060 | 1.305× | 3613 |
| Int8 | Long 2 | 7720 | 758 | 11598 | 0.705× | 2941 |
| Int8 | Short 2 | 2360 | 636 | 3622 | 0.764× | 805 |

The long literal is the same 140-character telescope reply used by the prior
repeat fixture; the short literal is its first clause as a stand-alone
sentence. Its sample count may vary between independent runs (synthesis is
not a bit-for-bit fixed waveform). Default long frames were delayed up to
4.650 seconds even in a direct fast consumer, and short/default round two
also fell below realtime; browser scheduling is not necessary to reproduce
the deficit. Quantized mode reduced total long synthesis wall time about 36%
and 43% in the two paired rounds, but did not eliminate multi-second stalls
or consistently exceed realtime. This is a small, sequential sample and does
not separate thermal/host contention, native inference and HTTP scheduling.
No claim about steady-state superiority is justified.

The local word-error screen was exact in all eight cases (60 expected words
per mode, zero edits). This is only one recognizer on two familiar synthetic
literals; it does not establish natural delivery, accent, perceived pacing,
emotional sensitivity or human intelligibility. The default remains unchanged.

## Buffering counterfactual: rejected

`ops/test_speech_buffer_candidate.mjs` executes the actual unchanged production
fixed-120 ms worklet and an isolated candidate with faster-rate startup or up
to 480 ms buffering / 500 ms first-arrival wait, plus bounded 240 ms/300 ms
rebuffer following starvation. These are not runtime options. Input is
ordered synthetic sentinel PCM (never actual audio); exact sample values and
order, full-sample completion acknowledgement, and late-media rejection
after Stop are checked in both implementations. Gap count, total and
maximum contiguous gap are measured between first and last rendered
sentinel, not from source speech's real silences.

```powershell
node ops/test_speech_buffer_candidate.mjs --input .vance/pocket-smoothness-direct-20261128/report.json --output .vance/pocket-smoothness-direct-REPEAT/buffer-replay.json
```

Node was unavailable on this PATH; the same source and production worklet
were executed in the available V8 JS runtime. Private output:
`.vance/pocket-smoothness-direct-20261128/buffer-replay.json`. All five
synthetic fixtures and eight actual **direct arrival metadata** counterfactuals
completed with exact sample order/acknowledgement; Stop retired both, with
no late nonzero output or completion acknowledgement.

| Trace | Fixed 120 ms onset | Candidate onset | Fixed / candidate silence | Fixed / candidate largest gap |
|---|---:|---:|---:|---:|
| Clean 2.44× synthetic | 288 ms | 288 ms | 0 / 0 ms | 0 / 0 ms |
| Clean 1.01× synthetic | 336 ms | 677 ms | 0 / 0 ms | 0 / 0 ms |
| Slow 0.57× synthetic | 1152 ms | 1504 ms | 4379 / 4123 ms | 69 / 304 ms |
| Observed default long 2, hypothetical | 1413 ms | 1760 ms | 11765 / 11424 ms | 720 / 720 ms |
| Observed int8 long 2, hypothetical | 992 ms | 1264 ms | 6229 / 5957 ms | 2000 / 2005 ms |

Fewer gaps are not necessarily better listening: the slow synthetic case
went from 68 to 14 interruptions, but added 352 ms onset and a substantially
longer worst interruption. Near-realtime clean startup regressed without
benefit, and four observed slower direct traces violated the onset gate.
Zero material gap-count wins without another regression. Reject this
candidate; no playback-buffer adjustment fixes sustained producer throughput
below 1×. No user-facing promotion or listening claim.

## Next evidence and optimization

The same probe can measure the exact current browser transport by running
without `--direct-only` (one round recommended initially). It checks actual
muted wire/posted PCM/completion sample parity, selected stock voice,
no fallback, the exact persisted full played receipt, no external tasks,
and strict owned browser/native closure. It captures normalized native-yield,
wire-arrival and worklet-post frame-time drift, plus actual onset, drain
and aggregate underrun; these are per-boundary monotonic clocks, not
absolute network latency. This would establish whether the transport adds
meaningful further delays. One clean browser proof should be coordinated
separately, not run simultaneously with native model experiments. A replay
from wire metadata remains an approximation; compare against the actual
browser underrun, with >100 ms difference limiting predictive value.

Prioritize producer timing over larger jitter buffers. Repeat the existing
matched native procedure in reversed mode order, recording system load at
each round and checking warm-over-repeat behavior; compare short
phrase-boundary streaming rather than cutting inside words. Int8 merits
further evaluation (same observed words, materially faster long synthesis),
but it is not an accepted production setting because worst-case stalls
persist. A candidate should consistently produce faster than realtime with
bounded frame gaps and maintain exact receipts, interruption and real human
listening quality before changing the default. The selected voice and
fallback behavior must remain usable independently of optional optimization.
