# Exact terminal digital-zero tail — isolated cadence research

**Not promoted.** Unlike the rejected leading-silence and extra-clause
synthesis studies, this examines a concrete trailing padding property
of the existing pinned Pocket renderer. It does not change generated
text, speculate on model speech, infer silence threshold from volume,
or perform another synthesis/model call.

The original hash-verified 24 native public stock WAVs (four voices,
three phrases, two takes) all contain **exactly 4,800 trailing
signed-zero samples (200 ms at 24 kHz)** after their final nonzero
sample. Each recording has exactly one leading zero sample (0.042 ms at 24 kHz). This is a measured
property of the archived corpus, not a guarantee about future output.
The primary browser streams whole original authorized text ranges
sequentially; the next render starts after the prior worklet drains.
Unnecessary padded silence could contribute to noticeable inter-range
gaps, though it cannot reduce model or first-reply latency.

## Closed candidate and gate

Research only: patch the exact current worklet source in the fixture,
not the runtime. The candidate may omit at most 2,880 still-unplayed
suffix zeros **only** after the terminal EOS for an intermediate
range with an exact 4,800-sample zero tail and at least one observed
nonzero sample. The entire remaining original prefix is rendered
unchanged, including every nonzero sample and any internal zero
silences. At least 1,920 original tail samples (80 ms), including those
already rendered before EOS, remain. No first-audio or final-range
change. A different or quiet nonzero tail, all-silent source, missing
EOS, or canceled range cannot authorize an omission.

Original transport sample count, actual rendered sample count and
omitted-zero count are distinct in the research finish event; the
existing current generation/range/ACK contract would require explicit
negotiation if ever integrated. Stop and duplicate/late events cannot
revive a range or claim finished playback. This is not production
media authority.

Eight exact held-out archived native PCM clips (second take of two
different phrases across all four voices) were fed to the real
production worklet source and its isolated candidate inside actual
owned Chromium V8, with a deterministic AudioWorklet processor
harness. Five controlled frame arrival schedules model a fast
producer, approximately real-time arrival, slower producer, uneven
arrivals and a deliberately late terminal marker. This is actual
captured waveform replay with simulated media scheduling, not live
carrier, real audio output, or measured acoustic gap. Each case
also checks a candidate final range, for 120 source executions.
Acceptance requires exact source prefix and counts, zero nonzero or
internal-pause loss, unchanged first signal and underrun, all
cancellation controls, no adverse schedule, at least 100 ms median
intermediate drain gain for both fast and steady arrival, and no
speculative omission before a delayed terminal event.

## Actual result

| Arrival schedule | n | Median drain gain | Range | Median omitted zeros | Aggregate underrun samples, before / after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fast | 8 | 122.67 ms | 122.67–122.67 ms | 2,880 | 0 / 0 |
| Steady | 8 | 98.67 ms | 85.33–122.67 ms | 2,432 | 0 / 0 |
| Slow | 8 | 18.67 ms | 5.33–69.33 ms | 512 | 134,400 / 134,400 |
| Uneven | 8 | 122.67 ms | 122.67–122.67 ms | 2,880 | 0 / 0 |
| Late terminal | 8 | 0 ms | 0 ms | 0 | 94,848 / 94,848 |

Reported drain time is quantized to 128-sample worklet quanta;
exactly 2,880 omitted samples are 120 ms, even when the simulated
finish-event difference is 122.67 ms. All 40 captured waveform/
schedule pairs preserved exact nonzero and internal-zero content,
counts, first-signal timings, and underrun samples. All eight
independent controls passed: middle pause, shorter and longer tails,
all silence, final range, low but nonzero tail, Stop before terminal
and Stop after terminal. The late terminal control made no omission.

The predeclared steady-arrival gain narrowly misses 100 ms, and the
slow-producer benefit is much smaller. **Reject without changing
the gate or production runtime.** A small benefit could exist for
early-terminal multi-range replies, but it neither solves the
dominant true model latency nor establishes more natural audible
cadence. No fresh native inference/synthesis, no user audio, and no
human rating. No production protocol or renderer changes.

## Reproduce

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv/Scripts/python.exe -u ops/probe_pocket_zero_tail_replay.py --corpus .vance/stock-voice-bank-dynamic-1 --out .vance/pocket-zero-tail-replay-new
```

With Node available, the same study source can use the original
verified corpus directly:

```powershell
node ops/study_pocket_zero_tail.mjs .vance/stock-voice-bank-dynamic-1 .vance/pocket-zero-tail-node-new.json
```

Actual report `.vance/pocket-zero-tail-replay-20261129/report.json`,
SHA-256 `33125cbc5d4625ff65e1d2e6e5b51138473d86e8107f6bcd826b0389e9c28edf`.
The exact source fingerprints stayed unchanged; the owned Chrome
job closed 11 active processes to zero with root exit 0. The report
stores source hashes and sample counts, not additional raw audio.
Exit 1 is the strict predeclared quality/benefit rejection, not a
failed browser lifecycle. No spending or provider effects.
