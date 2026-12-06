# Turning a held virtual part

This is an experiment for rotating a part about a **known single axis** after the hand has already engaged it. The predictor estimates turn angle between webcam frames and corrects it when a new view arrives. A five-finger glove, a captured finger pose or a new physical webcam test was not available for this replay. See the sibling `recorded` directory for independent measured rigid-body data and the sibling `grab` directory for grip acquisition and release.

## What changed in the replay

P95 means that 95% of the samples had a smaller absolute orientation error. The same estimator timing, motion, visual samples and radio delivery sequence were replayed for all compatible configurations. Each design at 30 Hz had 67,440 scoring instants across 240 scenario replays. They share six motion/packet seeds. These samples do not represent independent people or 240 physical trials.

| Configuration | Visible p95 | Hidden, last optical fix at most 150 ms old, p95 | Entire 250 ms camera blackout, p95 |
| --- | ---: | ---: | ---: |
| 30 Hz webcam, hold last pose | 12.96° | 28.19° | 70.47° |
| 30 Hz webcam, constant-velocity prediction | 6.50° | 20.30° | 49.63° |
| 30 Hz webcam, index IMU | 3.96° | 10.47° | see results.json |
| 30 Hz webcam, thumb and index IMUs | 3.46° | 9.82° | 15.52° |
| 30 Hz webcam, five IMUs, pinch-aware | 3.65° | 9.30° | 15.33° |
| 30 Hz webcam, median of all five IMUs | 7.66° | 15.15° | 30.26° |
| 30 Hz webcam, palm IMU | 10.43° | 18.88° | 37.70° |
| 60 Hz webcam with constant-velocity prediction | 5.07° | 15.27° | see results.json |
| 120 Hz webcam with constant-velocity prediction | 4.39° | 15.37° | see results.json |
| 60 Hz webcam with thumb and index IMUs | 3.08° | 8.80° | see results.json |

Across these assumed motions, increasing frame rate and using two task-relevant IMUs together gave the strongest typical performance. The extra three sensors offered intermittent backup when the pinch sensors both lost packets. Five sensors also incur additional communication and packaging costs excluded from this replay. An index-only sensor was useful even under the assumed jitter. Improving the camera was competitive with that sensor in good visibility. The simulated camera upgrade held per-frame accuracy and pipeline delay distributions fixed. A real 120 Hz camera can have different exposure, resolution, processing latency and lighting requirements.

A physical distinction matters. If the user pivots a part using the fingertips while the palm stays still, early hidden p95 was 6.16° with two participating sensors and 35.11° with a palm sensor. If the fingers fiddle while the intended object stays still, two sensors incorrectly drive the object and increase early hidden p95 to 11.79°, compared with 5.86° for camera-only prediction and 1.98° for hold-last-camera. Finger angular velocity alone cannot distinguish a grasped object following a finger from a finger sliding across it. The image must remain anchored to the actual interaction, or an independently sensed physical controller/contact constraint must define what motion is intended.

### Long outages and visual corrections

| Imposed camera blackout | 30 Hz optical CV, hidden p95 | Thumb/index hidden p95 | Five hidden p95 | Five, p95 visual return step |
| --- | ---: | ---: | ---: | ---: |
| 100 ms | 23.10° | 10.57° | 10.01° | 9.16° |
| 250 ms | 49.63° | 15.52° | 15.33° | 28.78° |
| 500 ms | 106.09° | 51.14° | 50.92° | 93.17° |
| 1000 ms | 112.12° | 90.44° | 89.35° | 91.65° |

When confidence expires, the estimator freezes its angle. The table continues scoring that frozen angle against the moving reference until a new optical observation arrives. The return step is the difference in the estimate immediately before and immediately after the first new visual correction, both evaluated at that same delivery time. Large corrections can cause a held virtual part to jump. An interface should indicate that input is suspended and require a fresh anchor/re-engagement after an expired turn. While returning from a short gap, a visual blend can hide a step, but adds display lag which the table does not include. The existing A5 clutch's approximately 150 ms release/inactivity policy remains authoritative. The 250 ms estimator horizon is intentionally a separate stress experiment in which the test harness holds engagement. These data do not justify extending a user's actual grab through that interval.

## Method and assumptions

- Four hand-target motion models exercise a coherent whole-hand rotation with reversals, an abrupt stop, independently pivoting a part using thumb/index, and fingers slipping while the object stays nearly stationary. A 144 Hz logical display clock scores the known continuous task angle. It does not include scan-out, tracker inference or physical screen response beyond the assumed camera delay.
- Six repeatable seeds shift motion, dropout phase and packet noise. Two radio/camera profiles vary optical angle noise (0.6° or 1.2° standard deviation), visual drop probability (1.5% or 8%) and capture-to-delivery delay (19–27 or 32–54 ms). Absolute angle observations model an already-working calibrated planar optical tracker. Real landmark swaps, non-uniform depth error and low-light failure can be worse.
- Every mounted sensor emits a local angular rate at 52 Hz and has its own noise, mount-scale error, residual bias, clock offset and independent packet loss. The rough profile introduces asymmetric radio interruption on thumb and index, including a brief overlap. Radio delay ranges from 8–15 or 11–32 ms before host processing. The battery, radio traffic as additional roles are added, magnetometers, global position, tactile contact sensing and rendering cost are outside this model.
- Each synthetic role receives the same time series whether tested alone or as part of a larger layout. The five-role predictor prefers thumb and index for this particular pinch. When neither rate is fresh, its fallback takes the median of available other fingers. A separate five-median comparator lets the inactive fingers vote even while the pinch pair is available. Results with different participating fingers, grip mechanics and mounts must be measured separately. One six-axis IMU on a finger cannot determine all of that finger's joint angles or its absolute position.
- Every accepted optical fix is stamped at capture. On delivery the estimator applies its correction at that capture time and replays since-capture rates that have arrived. Rates expire after 45 ms. Missing fresh rates fall back to causal velocity from recent optical history. Predictions freeze at a maximum optical age of 250 ms. The camera-only comparisons include hold, bounded constant velocity and an 80 ms exponential velocity-decay alternative. Optical velocity uses a comparable time window at all frame rates.
- Visible means all scoring instants outside an imposed blackout window, including random frame losses and recovery transients. Hidden spans nominal first suppressed sample time through first returned data delivery. Early-hidden adds the condition that the preceding optical capture is at most 150 ms old. P95s pool samples, so outage duration and movement speed influence the answers. The generator keeps movement target angles within one unwrapped revolution. If more than 180° occurs unobserved, the absolute number of turns is ambiguous.
- Orientation improvement is a model judgment. There is no directly measured glass-to-glass latency or proof of negligible error. Faster displays and cheaper batteries cannot correct mismatched sensor and object motion.

## Reuse with A5 on a bench

Run from this folder using Node.js. No dependencies are needed.

```powershell
node --test turn-fusion.test.mjs
node benchmark.mjs
```

`results.json` contains the pooled metrics for each motion, loss duration and radio profile. `paired-runs.jsonl` contains each alternative on every individual scenario. They regenerate deterministically.

```js
import { TurnFusion } from "./turn-fusion.mjs";

// Instantiate on verified engagement with a new reference angle.
const turn = new TurnFusion({ roles: ["thumb", "index"], horizonMs: 150 });
turn.optical({ t: exposureMs, angleDeg: observedAngle }, opticalDeliveryMs);

// One call per received A5 bridge role snapshot. Axes/signs below must be measured.
turn.fromA5("index", snapshot.roles.index, snapshot.bridgeId, receivedMs,
  { axis: calibratedIndexAxis, sign: calibratedIndexSign, transportMs: measuredHostDelay });
turn.fromA5("thumb", snapshot.roles.thumb, snapshot.bridgeId, receivedMs,
  { axis: calibratedThumbAxis, sign: calibratedThumbSign, transportMs: measuredHostDelay });

const { angleDeg, status, ageMs } = turn.at(paintMs);
```

All timing inputs must share a monotonic clock domain, with delivery events consumed in delivery order. The capture timestamp must be measured or bounded independently. A callback timestamp in place of shutter time would cause lag and can double-count motion between exposure and arrival. The A5 bridge uses host-measured age plus a queue estimate. Its absolute minimum radio transport remains unknown and belongs in the bench timing budget. The adapter differentiates the bridge's bias-corrected cumulative angular travel across contiguous measurements and breaks continuity at a new integration epoch, bridge, chip or calibration mapping. The integrated travel is a local component. Use this estimator only with a calibrated task axis that stays aligned to that local component during the intended gesture. A joint projection using full per-finger orientation and calibration is needed for a general 3D free-turn gesture. Do not double-integrate accelerometers to manufacture absolute translation.

An informative first bench run keeps the grip engaged, records the index and thumb on the same time base as the camera, rotates a physical marked reference, and scores an independently filmed target including stops, slip and regripping. Evaluate the same file with each role removed and then compare instrumented roles added for middle/ring/little-finger tasks. The five-vs-two incremental benefit is so small for a pinch in this model that common timestamp, ground truth, mounting and fit errors could easily obscure it.
