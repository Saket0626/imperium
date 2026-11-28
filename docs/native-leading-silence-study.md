# Native speech leading-silence screen: no runtime change

The [actual matched audio-native conversation](native-voice-conversation-study.md)
returned the correct final sentence in both timing arms. Vosk aligned its
first word at 600 ms in Patient and 840 ms in Quick, relative to returned
PCM. Is this practically removable silence, and could cutting it improve
first-word latency without damaging delivery?

## Exact source and sample-domain decision

The two completed synthetic 24 kHz mono PCM16 WAVs are unchanged originals
from the prior matched actual LFM3 run. Their exact SHA-256 values match the
prior independent word screen. Neither begins with even one digital-zero
sample. The first signed samples are 67 (Patient) and 28 (Quick); weak
nonzero energy persists throughout the leading waveform. The first sample
with magnitude greater than 128 occurs at 665.375 ms and 904.083 ms,
respectively. The onset of recognized speech is earlier than those strong
samples, which prevents a threshold alone from establishing a breath-free or
speech-free prefix. This is **quiet energy, not proven digital silence**.

An exact-zero-only, bounded 500 ms trim is therefore a no-op on both clips.
It would preserve every nonzero sample, but cannot improve these measured
clips. No runtime exact-zero trim is added just for that no-op.

For comparison only, an isolated research candidate scans consecutive quiet
20 ms blocks (peak ≤128, RMS ≤100), preserves at least a 150 ms quiet-window
guard before the first stronger block, and limits removal to 500 ms. It
cuts at a whole sample/block boundary without resampling, fades or changing
the retained suffix. The candidate is not an installed renderer or user
setting. These limits are a reproducible trial, **not validated criteria for
detecting silence or breaths**.

## Actual offline comparison (2026-11-28)

| Measure | Patient | Quick |
|---|---:|---:|
| Original duration | 2,960 ms | 3,200 ms |
| First nonzero PCM | 0 ms | 0 ms |
| Consecutive low-energy research blocks | 660 ms | 900 ms |
| Exact-zero-only cut | **0 ms** | **0 ms** |
| Research quiet cut | 500 ms | 500 ms |
| Samples removed by research cut | 12,000 | 12,000 |
| Nonzero samples removed | **11,896** | **11,936** |
| Removed peak / RMS | 124 / 42 | 104 / 38 |
| Retained samples, exact byte-for-byte suffix | 59,040 | 64,800 |
| Original → research first recognized word start | 600 → 120 ms | 840 → 360 ms |
| Original → research first recognized word end | 780 → 300 ms | 1,020 → 510 ms |
| Original / research word errors on expected sentence | 0/9, 0/9 | 0/9, 0/9 |

The four original/candidate waveform decodes ran against the existing local
Vosk model in 4.490 s. Both candidate openings still aligned the same first
three words and matched the complete expected nine-word sentence. The
exact-zero arm is byte-identical to the original and shares that same
evidence. This recognizer screen does not establish absence of truncated
breath, intended quiet vocal onset, expression or a perceptible cut. The
research candidate demonstrably deletes nonzero samples, even though the
retained suffix is exact and recognized words match. Therefore it fails the
strict no-speech-loss acceptance gate and is **not promoted**, even behind
an opt-in runtime switch. No actual native model or browser ran again.

The candidate waveform-relative first-word shift (480 ms measured by this
recognizer) is not a measured improvement in first intelligible output from
end of user speech. In an actual streaming producer, future speech samples
may not yet be generated when the early quiet frames arrive. Removing them
also changes playback headroom. We cannot assume that the full removed
duration translates to earlier audible output.

## Concrete next root-cause measurement

The preceding actual browser trace recorded planned queue delay at each
source schedule. The completed Patient and Quick responses each had an
initial 65 ms scheduled buffer lead; later minimum planned delay was
34.333 ms and 63.667 ms, respectively. The captured traces do not establish
repeated output guard resets or a material scheduling underrun. Reducing
the initial guard blindly could consume that Patient headroom. No guard
change is justified from these observations.

The next useful native measurement is to bind each PCM packet's exact
cumulative sample offsets, arrival timestamp, scheduled start and actual
drain event to the independently aligned first-word waveform offset. It
would distinguish time spent generating quiet/native speech samples from
playout buffer delay, then permit a matched test of a supported producer or
safe startup-guard change only if that boundary shows material headroom.
Neither the current WAV files nor the old schedule-only trace provide that
sample-to-packet association. Continue pursuing actual speech quality from
measured production rather than nonzero-amplitude trimming heuristics.

## Reproduction and evidence

Five pure sample-domain tests pass: exact zero prefix conservation, bounded
no-empty output, low-energy cut explicitly counted as nonzero removal,
early strong/insufficient-guard abstention, invalid format rejection. Ruff,
format and compile checks pass. All clips and decoded-text-free reports are
synthetic research artifacts only. Original WAVs were never overwritten.

```powershell
.\.venv\Scripts\python.exe ops/test_native_leading_silence.py
.\.venv\Scripts\python.exe ops/probe_native_leading_silence.py --source .vance/lfm3-conversation-matched-20261128 --out .vance/NEW-leading-silence
```

Private evidence: `.vance/lfm3-leading-silence-20261128/report.json` and two
research-cut WAVs, with exact source and retained-suffix hashes. No actual
listener rating, spoken-delivery comfort claim, new native synthesis,
physical microphone, provider or spend. No production files changed.
