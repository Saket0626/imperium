# One-time Pocket prebuffer: optimistic lower bound (rejected)

The earlier [bounded adaptive startup and midstream rebuffer](pocket-speech-smoothness-study.md)
lost its matched quality/onset gate. This distinct experiment asks a more
favorable question before implementing another actual watermark: with
perfect knowledge of the future packet arrivals, can *one* startup delay
improve continuity enough to justify up to one extra second before audio?
The alternative is not a new Runtime mode. Current 120 ms streaming preroll
and the explicit [Smooth playback](studio-smooth-playback.md) option remain.

## Count-only method

Use the exact 16 complete archived frame-arrival headers (12 direct adapter,
four browser wire traces) from the previous pinned Alba trials. Quantize
arrivals to the current 128-sample, 24 kHz render clock. The default start
is the first quantum with ≥2,880 samples buffered, or a complete shorter
clip. A continuous output starting at time `t` must have every frame at
source sample offset `p` available by `t + p/24000`. Therefore the largest
arrival-minus-offset deadline determines the **earliest possible** start
with zero starvation. Replay the ordered frame counts at each maximum
extra startup cap (0, 250, 500, 1,000, 1,500 and 2,000 ms), never wait past
the known zero-gap start. Later startup cannot worsen an interleaved gap
under these fixed arrivals. This is a hindsight oracle, unavailable to a
real causal predictor, and a favorable bound for any single startup delay.

The predeclared gate: every browser wire trace with ≥1 s baseline
interleaved gap must halve the total gap **and** limit maximum gap to
250 ms with ≤1 s added startup, even with hindsight. Replays conserve exact
ordered sample counts and only calculate completion at full drain plus end;
Stop suppresses later samples and completion in the count-only model. This
is not an actual worklet Stop test; the earlier production/synthetic
sentinel worklet test already checks that behavior. No production code,
PCM, voice, sample alignment, playback ACK, or authority changes. Real
waves have inherent silence/onset; frame-count gaps do not assert audible
silence, first intelligible voice, or perceived comfort. Browser events
also count from significant source PCM and have scheduling differences.

## Actual archived-arrival result

| Browser wire trace | Baseline gap / max gap | Best possible ≤1 s gap / max | Best possible ≤2 s gap / max | Minimum extra startup for no gaps |
| --- | ---: | ---: | ---: | ---: |
| Default short | 1,669 / 229 ms | 672 / 155 ms | 0 / 0 ms | 1,669 ms |
| Default long | 3,280 / 229 ms | 2,283 / 229 ms | 1,280 / 213 ms | 3,280 ms |
| Int8 short | 693 / 165 ms | 0 / 0 ms | 0 / 0 ms | 693 ms |
| Int8 long | 2,267 / 661 ms | 1,269 / 661 ms | 267 / 267 ms | 2,267 ms |

The short default trace passed; both long traces failed the gate even with
perfect foreknowledge. The short int8 trace was below the slow-trace gate.
All four examples' last-sample drain time is unchanged at every oracle
option: startup simply shifts some starvation before the first sample. The
archived direct traces are more variable and can need up to 11,765 ms
extra delay to eliminate all starvation. The count-only baseline interleaved
gap estimates versus actual browser worklet underrun are respectively
1,669/1,408, 3,280/3,280, 693/635 and 2,267/2,261 ms; the first mismatch
exceeds the prior 100 ms predictive caution. These are 16 sequential
metadata traces on one host, not representative human or population data.

**Decision: reject another adaptive watermark promotion.** A causal startup
detector cannot reliably overcome an unseen multi-second producer stall
with a one-second extra onset budget where this optimistic oracle fails.
No native rerun, intermediate runtime knob, automatic switching or new
backend. The real next performance dependency is faster/stabler native
PCM production, not a different queue threshold; keep the existing explicit
trade-off while pursuing that with distinct verified resources. Full
phrase buffering remains the honest optional path for avoiding
within-phrase starvation, at the established later onset cost.

Evidence `.vance/pocket-prebuffer-frontier-20261130/report.json`, SHA256
`aae886688fc82013db2268e5fbc1d68d6443e15ff1c0a911eaf16e0f89d223e5`.
Exact archived sources:

- `pocket-smoothness-direct-20261128/report.json` SHA256
  `02ee91be155f9321208ae0f3781f79bd274c38e16224eff0313a77fa26ff727f`.
- `pocket-smoothness-browser-20261128/report.json` SHA256
  `659037e87ddb04da0c6154215c588962c21840e9866dfba5fa6ce8182b9bf9d6`.

Four focused Python tests passed (fast/known-stall/short-EOS/malformed
traces), Ruff check/format clean. Reproduce without browser/native/model,
network, PCM or spending:

```powershell
$env:PYTHONPATH='ops'
.\.venv\Scripts\python.exe -m unittest ops.test_pocket_prebuffer_frontier
.\.venv\Scripts\python.exe ops/analyze_pocket_prebuffer_frontier.py --input .vance/pocket-smoothness-direct-20261128/report.json --input .vance/pocket-smoothness-browser-20261128/report.json --output .vance/<new-report.json>
```
