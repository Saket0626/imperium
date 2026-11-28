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

### Matched actual browser extension (2026-11-28)

```powershell
.\.venv\Scripts\python.exe ops/probe_pocket_smoothness.py --out .vance/pocket-smoothness-browser-REPEAT --rounds 1
```

The coordinated one-round extension completed with eight exact utterance
measurements: both modes, both literals, fast-consumer direct and actual
muted Chromium. Private evidence:
`.vance/pocket-smoothness-browser-20261128/report.json`. The production
worklet, speech stream and voice source digests match the preceding direct
study. Both Chrome jobs proved root wait zero, zero active owned processes,
and completed browser body; both Pocket child handles and listening ports
closed. Each browser short had exactly 58,560 samples and each long 192,960
samples across native PCM, wire, worklet and drain. All exact full played
receipts were present with the same selected Alba voice, no fallback,
provider calls, external work, microphone, spending or physical listener.

| Mode | Literal | Direct native wall ms / sustained ratio | Browser native wall ms / sustained ratio | First browser signal ms | Browser underrun ms | Browser drain ms |
|---|---|---:|---:|---:|---:|---:|
| Default | Short | 696 / 4.640× | 4938 / 0.587× | 2253 | 1408 | 5269 |
| Default | Long | 6319 / 1.258× | 12809 / 0.712× | 2489 | 3280 | 13128 |
| Int8 | Short | 541 / 5.507× | 3396 / 0.803× | 1356 | 635 | 3765 |
| Int8 | Long | 1486 / 5.763× | 10527 / 0.850× | 1957 | 2261 | 11726 |

For the four browser cases, normalized per-frame native-to-wire timing
drift had maximum absolute magnitude 27–43 ms; wire-to-worklet-post drift
was at most 0.6 ms. These are relative arrival differences, not absolute
one-way delay, internal worklet delivery, or acoustic timing. They are small
compared with the measured multi-second underruns. Browser presence/run
order or host load may affect native throughput, so the direct producer
ratio should not be treated as a steady-state browser predictor. The
evidence does show that wire/post delivery maintained frame timing while
the native producer supplied less than realtime during all four browser
utterances.

The long sample's actual int8 browser underrun improved 31%, first signal
21%, and drain 11%; short improved 55%, 40%, and 29%, respectively. Yet
the int8 browser long maximum native interframe gap increased from 307 to
849 ms, underrun was still 2.261 seconds, and neither browser int8 trial
exceeded 1× sustained ratio. This extension is **n=1 per case**, not a
population claim; the preceding exact Vosk screen was a different set
of direct utterances. Both modes' PCM was valid and non-silent, but there
was no human listener or perceived-quality test.

Replaying the four captured browser wire traces through the same isolated
buffer candidate rejected it again (private `buffer-replay.json` alongside
the browser report). Fixed-worklet replay underrun matched actual browser
underrun within 100 ms for three of four; default short differed by 261 ms.
All four candidate onset delays exceeded the 200 ms bound (299–384 ms);
int8 short also added 128 ms to its maximum gap. Exact sentinel drain,
completion acknowledgement and Stop passed. This approximation does not
supplant the actual browser record.

**Decision:** the current default remains unchanged. The measured
improvement and earlier exact word-error screen justify an explicitly
selected local quantized listening trial as the next test, not an automatic
promotion. The owner must be able to choose the existing voice path again,
and quantization's remaining stalls, timing variability and perceived
quality still need paired human evaluation.

### Explicit local listening-trial launcher

The opt-in launcher supports `--quantize-speech` (Python) and
`-QuantizeSpeech` (owner PowerShell wrapper). Quantization adds only the
pinned native Pocket binary's `--quantize` flag after the same offline
asset validation; the selected stock voice, language, rate, account,
permissions and work executor are unchanged. The flags
`--quantize-speech` and `--no-expressive-speech` are mutually exclusive.
The normal launch is still the unquantized Pocket path. No trial setting
is persisted to the user's voice preferences.

For a paired private owner listening session, stop any currently running
Studio first, then use the existing account ID in these commands:

```powershell
pwsh -NoProfile -File ops/vance-owner-studio.ps1 -Account <owner-account> -Offline -OpenBrowser -QuantizeSpeech
pwsh -NoProfile -File ops/vance-owner-studio.ps1 -Account <owner-account> -Offline -OpenBrowser
```

The second command restores the normal voice path for the comparison; no
provider credentials are loaded in either offline command. The existing
reviewed owner flow can likewise explicitly select quantization without
altering its authorization policy. Startup failure reports the failure
instead of automatically starting a second/default Pocket sidecar. The
existing installed-voice runtime fallback remains available if the
expressive sidecar later exits. Readiness/cleanup reports include
`expressive_speech_mode` (`pocket-int8-trial`, `pocket-default`, or
`system-installed`), which identifies the requested path, not an
intelligibility or comfort guarantee.

The optional Start Menu installer flag `-QuantizeSpeech` appends one
explicitly labeled **VANCE Studio - Quantized voice trial (Offline)**
shortcut, leaving all default shortcut definitions unchanged. Preview its
plan without installation:

```powershell
pwsh -NoProfile -File ops/install-vance-studio-shortcuts.ps1 -Account <owner-account> -QuantizeSpeech -PlanOnly
```

Production launcher source regressions test exact default/trial native
commands, unchanged child scope, exclusivity, readiness, startup failure
without retry, and owned cleanup. Copied PowerShell fixtures test exact
argument forwarding, unchanged offline credential behavior, and one
additional PlanOnly entry without modifying the actual Start Menu. They
do not start the assistant, model or speech sidecar. The actual paired
listening trial is still pending.

### Actual installed owner offline readiness (2026-12-01)

The installed optional quantized shortcut's existing owner recipe was
resolved privately, and its exact PowerShell wrapper invoked in
credential-free offline mode without opening a browser. Both the
Studio and warm-host guards were clear. Cold-owned launch reached
readiness in 47.687 s (private URL available at 48.390 s); actual
authenticated loopback session admission took 32 ms. Recognition
progressed from preparing to ready in 701 ms, with no failure reason.
All four public expressive stock voices, the PCM streaming transport,
local reminders/review and the work-media capability were present.
The native quantized readiness probe yielded 29,760 samples at 24 kHz
in 266 ms. The supervisor reported `owner-offline` and
`pocket-int8-trial`; carrier and external execution were unavailable,
and no provider workers started.

No owner turn, action, microphone or browser was used. Cooperative
Stop returned exit zero, all three supervised endpoint roles closed
and were reaped, and the exact enclosing owned job reported zero
active descendants and a signaled root without forced termination.
The one-use URL and stop files disappeared. Private evidence:
`.vance/owner-quantized-headless-20261201-1/readiness-redacted.json`
and `owner-report.json` in the same ignored folder. The earlier
[actual owner readiness check](studio-recognition-startup.md) used a
warm model lease with the default speech renderer (3.047 s launch,
78 ms authentication, 3143 ms recognition). Cold versus warm
startup is not a matched speech-engine latency comparison. Neither
run established a human-heard conversation.

The generalized readiness-only reproduction uses the existing
**optional** installed shortcut, refuses any active Studio or warm
host, and never emits its account, config, one-use URL or ready
payload. It captures only narrow capability booleans/counts, native
readiness timings and the redacted supervisor/owned-process cleanup.

```powershell
.\.venv\Scripts\python.exe ops/probe_owner_quantized_readiness.py --out .vance/owner-quantized-headless-NEW
```

### Actual installed default offline readiness after Copy and microphone fixes

The same bounded readiness helper now also accepts `--speech-mode standard`.
It privately resolves the installed **VANCE Studio - Offline** (not the
quantized trial, not warm quick start), validates the exact wrapper and
offline/cold flags, and runs its recipe headless without taking an owner
utterance, opening the browser, touching saved voice settings or loading
connected credentials. The new Copy protocol is negotiated, not exercised.

Actual default cold launch: supervisor 40.172 s, private URL 40.703 s,
authentication 32 ms, recognition ready in 477.515 ms. Four exact stock voices,
local review/reminders, expressive PCM/work media and capture/Copy protocol
were ready. Default Pocket synthetic readiness probe produced 29,760 frames
at 24 kHz in 391 ms. No provider workers, external execution, channel,
owner turn, physical microphone or browser. Cooperative Stop, exact owned
job active 0, wrapper exit 0, all three supervised ports/processes closed and
private URL/stop files removed. Private report `.vance/owner-standard-headless-20261128-latest/readiness-redacted.json`.

```powershell
.\.venv\Scripts\python.exe ops/probe_owner_quantized_readiness.py --speech-mode standard --out .vance/owner-standard-headless-NEW
```

Three focused shortcut/redaction/runtime guard tests passed. This runs the
existing installed standard recipe without changing shortcuts or defaults.
Different host conditions and dates mean the earlier quantized readiness run
is not a matched speed comparison. Neither run establishes acoustic comfort.

The generalized source passed three synthetic tests for exact shortcut
parsing, redaction and active-runtime refusal. It was not rerun against
the actual owner after generalization. The actual readiness evidence
above came from the original equivalent private probe.
