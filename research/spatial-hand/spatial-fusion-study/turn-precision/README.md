# Improving the thumb/index turn before buying hardware

**Recommendation.** Keep the two-module, contact-clutched turn as a bench candidate. The revised predictor improved held-out visible p95 from 3.72° to 2.61° on the same 30 Hz optical fixes and two 52 Hz gyros. That is still **2.28 mm of tangential error** at the rim of a 50 mm-radius part. The project's 1 mm objective at that radius requires about **1.146°**. A 1 s outage with ongoing motion remains unsuitable for fine placement.

This test covers the rotation of an already engaged part about a **known axis**, with the thumb and index pads held together. Press and release decisions are tested separately. An assumed visual angle is a measurement of the intended manipulation from a calibrated optical reference, such as an indexed physical control. This input is optimistic. On a free virtual part the renderer only knows its *commanded* angle. Feeding it back as a camera correction would be circular. The first physical test needs an independently tracked control/hand geometry for input and a separate encoder or side camera for scoring. If the optical input comes only from finger modules, unobservable slip can make both optical and inertial signals wrong together.

## Held-out results

Each configuration received identical packets. Metrics are pooled absolute angular errors, calculated at **all 134,880 post-warmup display instants** across 480 paired synthetic scenarios. An old or frozen angle continues to accumulate scored error. Held-out seeds, frequencies, amplitudes, phases, radio noise and timing differed from the original development runs. This is a within-model comparison; 480 cases share 12 motion/noise seeds and are not independent wearer trials.

| Scored interval | Earlier pair, p95 | Revised pair, p95 | Revised edge error at 50 mm |
|---|---:|---:|---:|
| Visible, including recovery transients | 3.724° | **2.612°** | 2.28 mm |
| Hidden, most recent optical fix ≤150 ms old | 5.507° | **3.298°** | 2.88 mm |
| Whole nominal 100 ms blackout, including camera return delay | 6.381° | **3.666°** | 3.20 mm |
| Whole nominal 250 ms blackout | 15.774° | **7.285°** | 6.35 mm |
| Whole nominal 500 ms blackout | 46.749° | **42.841°** | 36.52 mm |
| Whole nominal 1 s blackout | 87.381° | **85.329°** | 67.77 mm |
| Entire scored timeline including failures | 16.191° | **9.066°** | 7.90 mm |
| First 100 ms after the camera returns | **4.838°** | 5.233° | 4.56 mm |

Freshness coverage was 87.51% for both controllers, including 41.04% during hidden periods. The revised algorithm downweighted gyro motion to below 20% gain during **26.06% of its fresh samples**; this matters for responsiveness. The share of the entire timeline within 1 mm of *rotational-only* error at a 50 mm lever arm rose from **54.17% to 71.30%**. Conversion uses chord length 2 R sin(|angle error|/2) for discrepancies below 180°. Position, projection, display timing and hand discomfort add their own errors.

The full-timeline p95 improved on **403 of 480** paired scenarios and visible p95 on **375 of 480**. The absolute worst observed case increased from 105.923° to 109.143°. The p95 step at first visual reacquisition decreased only from 74.355° to 73.641° across all loss durations. Firmware and displays need an explicit loss/re-clutch state before applying large corrections. Results for the first 100 ms of recovery worsened on many individual replays, so visibly snapping to a new answer or hiding error with a slow blend should be evaluated separately.

## How the estimator works

1. With two role-verified gyro streams on a shared time axis, treat an interval-average rate as acting near the interval midpoint. Reconstruct past intervals by interpolating samples already received. Make a slope-limited extrapolation near the present for at most 33 ms and expire old rates. This should be changed if the physical driver delivers instantaneous angular rates instead of interval averages.
2. When an optical fix arrives, associate it with exposure time. Reconstruct that historical angle from available packets, correct the estimate there, and propagate forward. The model uses 57% optical correction gain to trade jitter against temporal lag. The midpoint comparator also uses this gain and a decaying fallback, so its score represents a bundle of changes.
3. Fit a bounded scale between recent integrated finger rotation and recent optical rotation. The fit uses no ground truth or scene label. Large finger travel across several optically stationary images gives evidence of slip. A second term reduces gain when several fixes spanning at least 95 ms have little dispersion and low slope. A genuine turn beginning in darkness after such a steady interval can be suppressed. The implementation and tests are in [precision-turn.mjs](precision-turn.mjs) and [precision-turn.test.mjs](precision-turn.test.mjs).
4. Use the same 250 ms maximum optical age as the comparison experiment. The A5 interaction itself has a shorter release/re-arm condition. This stress benchmark holds the contact engaged throughout each turn. The threshold alone is not a reason to extend a blind manipulation.

| Ablation on held-out cases | Wall-clock p95 | Visible p95 | Early-hidden p95 |
|---|---:|---:|---:|
| Frozen previous implementation | 16.191° | 3.724° | 5.507° |
| Midpoint integration, revised optical gain and fallback | 16.637° | 3.285° | 5.556° |
| Also extrapolate angular acceleration briefly | 16.402° | 3.020° | 5.868° |
| Also fit optical/gyro coupling | 13.268° | **2.555°** | 3.903° |
| Also attenuate rotation when optics establish stationarity | **9.066°** | 2.612° | **3.298°** |

On the simulated stationary-part/fidgeting-fingers condition, early-hidden p95 improved from 8.464° to 1.525°. On independent fingertip turns it improved from 5.022° to 3.778°. The ambiguity test covers the limit: if camera view disappears and both fingers twist at 90°/s for 130 ms with pads still closed, the part can turn 11.7° or the fingers can slide while it stays still. Both cases deliver the same finger data. Any estimate must be wrong by at least 5.85° in one world. It is possible to improve average performance without resolving this ambiguity.

## Reproduce

Use Node.js 18 or newer. From this directory:

```powershell
node --test precision-turn.test.mjs
node benchmark.mjs dev
node benchmark.mjs holdout
```

- [Development aggregate](dev.json) and [paired trials](dev-trials.jsonl) use six original seeds, four motions, two camera/radio regimes, and nominal camera losses of 0, 100, 250, 500 or 1,000 ms. The original pair reproduces the published 3.461° visible and 9.823° early-hidden p95. The candidate was finalized on this split.
- [Held-out aggregate](holdout.json) and [paired trials](holdout-trials.jsonl) use 12 separate seeds. The candidate parameters were fixed before this split was run. Development and holdout have different motion mixes, so compare the old and new controller **within** each set. Do not subtract the original 9.823° from the held-out 3.298°.
- [Stimulus generator](stimulus.mjs) derives from the [earlier benchmark](../turn/benchmark.mjs) and retains both timing/noise regimes. The rough case also drops both radios briefly. Camera and gyro streams for all models are identical. A 144 Hz logical clock scores the output from 350 ms into each 2.3 s sequence. Latency, bias, mount scale and clock offsets are simulated. The experiment makes no end-to-end physical latency claim.
- [Full per-configuration replay code](benchmark.mjs) calls only sensor events that have reached their delivery time. Optical reference angles and true object angles are generated independently of the estimator; the unobserved continuous truth is used only to generate inputs and score output. A phone/encoder recording and measurements of each real transport delay remain necessary for wearer-level acceptance.
