# Buffered Marius stock-voice gain — native research

## Actual product integration (November 29)

Normal local owner Studio now offers **Balanced Marius volume** only while
Marius is the selected expressive stock voice. The option starts off every
session and resets on voice change, private scope, mute or End. When enabled,
the existing complete buffered WAV path applies bounded linear gain in the
browser after an exact current response/voice binding. No system volume change,
persisted preference, model or additional render; format/peak/RMS/sample
limits fail closed to the original clip. This may delay first audio because
the whole chunk must be synthesized first. Off preserves literal streaming
and other voices. Work/wait use the same exact selected-voice gate and existing
opt-in rules.

Five exact Python-reference WAV cases passed, including480,000 samples,
immutable source/header, no clipping, safe bypass and half-even rounding.
Isolated V8 compute0–5ms; actual preview/primary helper1.5–5.5ms.
First pinned Pocket + muted Chromium run found the option disabled after Stop;
fixed terminal control sync and preserved failure. Corrected run passed all10
gates: exact preview RMS700→2500, full primary797→2500, stopped1525→2500;
exact samples/header, played40 characters, Stop heard0, off literal stream,
Alba unchanged, private retirement and no persistence or external work.
Final fixture-only visual rerun passed all11 gates, desktop and390px option
and tradeoff fully readable, no overflow. Strict native/bank/relay/Chrome12→0.
Final report `.vance/studio-marius-balance-20261128-3/report.json`, SHA-256
`19cd8fe8b1b42d66b32ce30e5a497ebee0dcff5a4f719a74aa0f20db4292241f`.
No physical hearing, subjective quality, live provider or first-audio latency
improvement claim. Below is the previous isolated study.

The owner-machine listening showcase initially had no audible playback
because Chrome was muted in the Windows audio mixer. That separate
problem has been resolved at the mixer; app gain cannot resolve a mute.
The recordings independently reveal a real level difference between
stock voices. This study evaluates **only already-buffered WAV gain**,
not system volume, model latency, carrier/media routing, nor primary
streaming calibration.

## Existing verified recordings

The exact stock probe report SHA-256
`f156c40a9a15201d97259fb2e1c67e0f6c47ce1b8432154535180e146186d849`
and all 24 individual PCM digests/sample counts were verified.
Whole-clip signed-16-bit RMS depends on the content and silence; it is
not perceptual loudness. The same three synthetic phrases and two takes
make this a meaningful descriptive comparison.

| Voice | n | Original RMS median | Original RMS range | Maximum absolute peak |
| --- | ---: | ---: | ---: | ---: |
| George | 6 | 2,704 | 878–3,087 | 25,903 |
| Alba | 6 | 3,723 | 2,328–4,282 | 21,959 |
| Anna | 6 | 2,952 | 1,392–3,731 | 19,274 |
| Marius | 6 | 437 | 241–1,453 | 14,131 |

Marius's median is about 15.8 dB below George's. The voice also varies
considerably across phrases. This is not a fixed guarantee of any
future utterance's level or peak. Increasing every Streaming PCM sample
by a gain above one cannot guarantee safe future peaks without knowing
the complete utterance; a blockwise limiter, clipping, or waiting for a
new full synthesis would change the existing playback contract. None
is introduced here.

## Bounded gain after a completed WAV

Only exact Marius stock PCM is considered. Use a single constant factor
for the entire canonical closed WAV:

```text
gain = min(4, 2500 / original RMS, 29490 / absolute peak)
```

The target is below the median ordinary RMS of all three comparison
voices. Abstain for near-silence (RMS below 100 or peak below 500), an
already-loud clip, a peak already at the ceiling, or gain less than
1.25. Never attenuate other voices. Round each sample exactly once,
preserving its sign/relative waveform, byte length, duration, sample
alignment and all silent zero samples; no variable gain, limiter,
nonlinear clipping or time stretch. A changed output cannot exceed
29,490 absolute magnitude (approximately 90% full scale).

Four deterministic source tests passed (including arbitrary valid
peak-limited signed samples, full-range safety, near-silence, byte-exact
other voices, truncation, and exact original-to-adjusted sample mapping).
The independent pure corpus check reproduced all 24 clips, with no
added clipping and all 18 other-stock PCM byte-identical. Marius's
six original clip median RMS increased 437 to 1,749, with maximum
adjusted peak 24,321. This remains a digital level measurement.

## Fresh held-out native proof

The experiment then generated six new varied fixed public Marius
utterances (company, ordinary words, a hypothetical uncertain receipt,
time contrast, science question and review reminder) with the same
pinned real float32 Pocket executable. Each was synthesized once,
then the actual same waveform was compared before/after gain. Three
archived second takes serve as additional held-out validation, although
their corpus-level summary was available when choosing the target.
Fresh utterances are independent of that corpus. Native renderer and
stock-bank ownership closed before unconstrained local Vosk evaluation.

| Held-out clip | Original RMS | Gain | Adjusted RMS | Peak | Vosk word errors, before / after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Archived 1 | 362 | 4.00× | 1,449 | 12,864 | 3 / 2 |
| Archived 2 | 1,240 | 2.02× | 2,500 | 22,101 | 4 / 4 |
| Archived 3 | 241 | 4.00× | 962 | 16,504 | 0 / 0 |
| Fresh quiet | 561 | 3.52× | 1,975 | 29,490 | 0 / 0 |
| Fresh telescope | 1,194 | 2.09× | 2,500 | 25,670 | 0 / 0 |
| Fresh uncertain status | 770 | 2.95× | 2,274 | 29,490 | 1 / 1 |
| Fresh time contrast | 1,132 | 2.21× | 2,500 | 28,609 | 0 / 0 |
| Fresh seasons | 687 | 3.24× | 2,226 | 29,490 | 1 / 1 |
| Fresh review wording | 825 | 3.03× | 2,500 | 21,006 | 0 / 0 |

All five predeclared gates passed: exact linear sample mapping/no
clipping; other stocks unchanged; held-out median gain at least 6 dB;
no held-out quiet clip below 3 dB gain unless headroom abstention;
no new word-error regression. Median gain was **9.63 dB**, minimum
6.09 dB across nine clips. Gain-only processing itself took median
18.3 ms and maximum 30.0 ms; no extra model or TTS inference, and
no sample-duration change. Native Vosk still decoded “sent” as “set”
in both uncertain-status variants and retained prior calendar-time
errors. Digital gain does not certify intelligible critical details or
resolve pronunciation; human hearing and preference remain unmeasured.

## Bounded integration proposal, not yet enabled

Any new gain feature should be explicitly optional and limited to an
already-complete, authenticated, current Marius WAV (existing buffered
renderer, stock preview, waiting clip, or existing nonunit-speed
playback). Bind the actual selected stock ID before rendering, prove
the output is current, transform only the closed PCM and retain original
reply, receipt, range, playback and authorization. Other stock and
incremental streaming paths must remain byte-identical. Do not alter
the user's mixer or volume. Label the distinction: a normalized
preview does not establish louder normal incremental streaming.
Forcing all Marius replies through buffering could increase first-audio
delay and is not a default recommendation. A private before/after
listening choice may be useful before any owner opt-in. No production
changes or gain defaults were made by this study.

## Reproduce

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_buffered_stock_gain
.venv/Scripts/python.exe -u ops/probe_buffered_stock_gain.py --out .vance/buffered-stock-gain-corpus-new --corpus-only
.venv/Scripts/python.exe -u ops/probe_buffered_stock_gain.py --out .vance/buffered-stock-gain-native-new
```

The native command requires existing cached pinned assets and no active
Studio/warm-model lease. Evidence:

- `.vance/buffered-stock-gain-corpus-20261128/report.json`,
  SHA-256 `df2540efbf62aefec60c7f94f6344158e0ce4bcf9b70ccb8ffeaa0110e0ed879`.
- `.vance/buffered-stock-gain-native-20261128/report.json`,
  SHA-256 `bb1de6b5e9a6e8c51258f04defec0ec212a62df5b7cd5e4e02b37dd78f718901`.

All exact source digests stayed unchanged; the owned native process
and stock-bank loopback port verified closed. No new audio saved,
real user device, paid/provider service, model or spending.
