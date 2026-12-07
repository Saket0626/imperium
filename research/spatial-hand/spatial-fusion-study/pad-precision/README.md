# Thumb–index contact before a hardware order

**On held-out simulated hand motions, the revised pad controller completed 623 of 672 intended grab-and-release sequences. The previous deliberate controller completed 480.** Both resisted every one of the original 480 negative attempts. The p95 time to a confirmed grab fell from 56.10 to 48.54 ms; its median improvement on the same 480 successful attempts was 8.05 ms. A reversible visual preview can appear at 25.15 ms p95. For the bench, the main gain is maintaining the selected target while a **single** proximal marker disappears. The p95 latency still excludes the display and is substantial.

## Paired results

All times are synthetic physical-contact-to-software-event times in ms. Each column uses the same exposure, inertial and pad packet stream. A completed sequence requires a confirmed grab, uninterrupted hold and release after the true finger separation. An early release, duplicate engagement or loss before release cannot earn a completion. Completion is counted at the final release whether or not another event occurs subsequently; duplicates are also counted independently.

| Final 96 seeds, original cases | Complete / 672 | Unwanted / 480 | Confirm median / p95 | Release median / p95 |
|---|---:|---:|---:|---:|
| Frozen two-sample pad, previous A5-style aim | 534 | 104 | 19.80 / 25.15 | 20.56 / 24.12 |
| Frozen 40 ms pad plus previous aim | 480 | 0 | 52.24 / 56.10 | 20.56 / 24.12 |
| New two-dimensional aim, 32 ms press, two pad samples to release | 623 | 0 | 44.18 / 48.54 | 20.63 / 23.93 |
| **New aim and 32 ms press, with thumb/index corroboration for early release** | **623** | **0** | **44.18 / 48.54** | **22.14 / 31.80** |
| New aim and 88 ms press, same release guard | 623 | 0 | 100.25 / 104.34 | 22.14 / 31.80 |

Seven seeds had an inactive pad across each of the seven positive scenes, explaining 49 misses. While 95 ms of thumb occlusion straddled the moment of contact, the 32 ms controller completed **89/96** versus **35/96** for the 40 ms original. During the 250 ms thumb occlusion the counts were **89/96 versus 0/96**. The index marker remained visible and the comparison assumed its calibrated pad footprint fit inside a stationary, planar target. Moving behind a second part, watching only the hand silhouette, rotating the wrist, or obscuring both fingers changes that conclusion.

The controller can refuse to select despite a healthy pad. In the 65° rotated, single-marker test it completed **46/96**, compared with 89/96 on the nominal facing direction. Fitting one universal projected pad offset to every hand orientation would be unjustified.

## Consequences of using it outside that first task

- **Long brushes and intent.** Across 576 additional hard negatives, the 32 ms controller triggered **356** times and the 40 ms incumbent **437**. The 32 ms controller accepted 89/96 each of 48 ms and 80 ms unintended brushes. The 88 ms setting rejected every one of those brushes and still triggered **178/576** times on indistinguishable depth and intent twins. A single selection plane or an explicit focus step is essential when two parts project to the same place. If an irreversible CAD edit is needed, use a separate explicit confirmation. Reversible hover or provisional drag can be faster.
- **Why an early guess cannot fix everything.** The wrong-depth and unintended full-touch trials have exactly the same shadow, pad states and both proximal gyro streams as a legitimate grab. The runner asserts literal equality of those generated streams for sample seeds. More controller tuning cannot decide which label is true for those identical inputs. The negative mix is deliberately adversarial. Its frequency has no interpretation as an expected real user's error rate.
- **Releasing a part that is still held.** A three-sample (24 ms) false-open in the middle of a stationary hold caused the 32 ms pad-only variant to release early and re-engage in 89/96. Two independent thumb/index rates supporting an opening motion permit fast release; otherwise the revised guard requires 24 ms stable opening. It had **0/96** premature releases and completed 89/96 there. This adds 7.87 ms to nominal release p95 compared with simple two-sample release. A longer contact fault can still look like real separation, and a glitch during a motion with the same inter-finger rates as opening can defeat the guard.
- **Stuck or interrupted hardware.** A pad stuck at startup never arms. With the pad stuck after a grab, a visible reopened hand contradicts the digital signal and ends ownership as a loss. A stopped pad stream expires. Across those last two scenarios, the revised policy flagged all 178 successfully acquired faulted holds; the previous policy left 178 held without detecting failure. A deliberate 74 ms radio outage which later resumes during a real hold also caused 89/96 losses with the new policy. Across 864 intentionally difficult positives the new policy completed 313, the old deliberate policy 302; the new policy lost 267 holds to detected faults and interruptions. Use these counts together when choosing how long a real outage should freeze or cancel control.
- **Radio timing.** The ordinary runs sample the pad every 8 ms, impose 1–5 ms effective onset uncertainty and deliver a sample 3–7 ms after exposure. At a 30 ms connection interval with each sample batched to the next event plus 4 ms delivery, the new controller's p95 reached **72.49 ms for grab, 50.03 ms for release, and 47.45 ms for preview**. This sensitivity adds batching to the pad only. Real firmware and host buffering must be measured. Each sample retains a source timestamp. The test assumes enough buffering to deliver all samples at that connection event.

## Mechanics of the controller

The fixed 640 × 360 working-plane target is centered at (319.5, 179.5) pixels with radius 46.8 px. Its interaction volume is intentionally scoped. For a pair, it takes the marker midpoint with an 8 px error allowance. For a single visible finger the controller estimates the pad location from a horizontal 18 px proximal-to-contact offset at the 24 px marker scale, with a 19 px uncertainty radius at that scale. Both recent frames must contain the entire uncertainty disk within the target. The last observation may be at most 60 ms old; two adjacent frames can be at most 55 ms apart. A camera frame missing both breaks continuity. These dimensions are hypotheses for this one desk layout. Measure them after remounts, from multiple orientations and for each hand before relying on a one-marker acquisition.

The pad arms only after observing two open samples. Two pressed samples can issue a reversible preview; continuous pressure for 32 ms permits acquisition. A missed aim at commit consumes the press until fingers separate. Held ownership can release during hidden-hand periods. A pad stream missing for more than 48 ms, or two distinctly reopened images while the circuit still reports closed, cancels the action and emits `loss`. Movement during a prolonged camera blackout is subject to the separate rotation controller.

The gesture-plane rates use positive thumb rotation for thumb motion **toward** the index and positive index rotation for index motion **away from** the thumb. Opening therefore yields positive `index.rate - thumb.rate`. Values are in degrees/second in a calibrated common projection, **not raw sensor Z axes**. Recalibrate signs, axes and projected geometry when swapping hands or changing mount orientation. For early release, the rate difference must exceed 45°/s, both source samples must be no more than 42 ms old and source times must differ by at most 21 ms. Motion out of the plane can invalidate that local model. A separate 24 ms stable-open path supports genuine distal-only release.

Use monotonic ms on one clock for source time `t` and actual arrival `at`; tick with wall-clock progress during silence. A single request or packet snapshot with unknown clock offset cannot supply these timings.

```js
import { PrecisionClutch } from './precision-clutch.mjs';
const grip = new PrecisionClutch(32);
grip.input({kind:'vision', t:exposureMs, at:arrivalMs, points:visibleFingerMarkers});
grip.input({kind:'imu', role:'index', t:gyroMs, at:gyroArrivalMs, rate:calibratedIndexRate});
grip.input({kind:'contact', t:padMs, at:padArrivalMs, pressed:contactClosed});
grip.tick(nowMs);
```

## Reproduction and next evidence

Run `node --test precision-clutch.test.mjs` and `node run.mjs` with Node 18+. The runner reuses the sibling grab package's frozen scenario generator and both original contact baselines. It selects among 24, 32 and 40 ms dwell on **development seeds 1301–1336**, restricting to zero original-case false selections, maximizing completions and then minimizing median delay. Seeds **2501–2596** exposed a premature-release response to pad chatter. We implemented the differential-gyro release option after that finding, and used **4501–4596** for a fresh final check. All split results, comparison rows, scenario counts and timing quantiles are in [results.json](results.json). The 88 ms option is a separate sensitivity for longer brushes. Report p95 latency only alongside coverage, because the suppressed attempts have no finite response time.

The test's binary pad has modest onset bounce; six-axis human skin motion, sweat, real short-to-ground faults, multi-user fit, clock synchronization and display latency are unmeasured. Tape a passive conductive bridge to one digit and run both sensing terminals from a **single** circuit on its opposing digit, or use one wired controller for both pads on the desk. Record contact with an independent witness. The critical trials are sustained accidental brush, deliberately touching in front of the wrong part, a brief contact break while still holding, a genuine release out of view, and fingers twisting around a stationary part. See [physical trial](../PHYSICAL_TRIAL.md).
