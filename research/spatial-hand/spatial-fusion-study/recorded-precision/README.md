# Rotation precision with the existing camera and gyro rates

**A half-strength, bounded angular-acceleration predictor improved rotation on all six previously unused recordings. At the same 30 Hz camera and 52 Hz gyro rates, pooled visible p95 fell from 3.99° to 3.06°.** Two independent slow recordings reached 0.54° and 0.69°. Fast movements, extended hiding and mounting error still exceed a 1 mm precision target on a 50 mm lever. This work changes software predictions, with zero purchases.

## Source, split and measurements

We used the [BROAD dataset at a pinned revision](https://github.com/dlaidig/broad/tree/7e2f8189bb4a3ac91eae32c69b6bc87f08a6e2ad). The gyroscope and optical orientation were recorded on a real co-rigid assembly. D. Laidig, M. Caruso, A. Cereatti and T. Seel made these data available under CC BY 4.0. Here we subsample, delay and mask the original measurements. [Primary paper](https://doi.org/10.3390/data6070072) · [License](https://creativecommons.org/licenses/by/4.0/)

- **Development set.** The original six recordings 01, 04, 06, 08, 19 and 21. Before scoring the held-out set, the script selects gain and acceleration cap that minimize the *equally weighted mean of the twelve recording/condition visible p95s* across nominal and stress. Search includes the previous predictor and four combinations. Selected gain 0.5, cap 30,000°/s². These numbers are tuning parameters.
- **Held out.** Whole separate recordings 02 slow rotation B, 05 slow rotation with breaks B, 07 fast rotation B, 09 fast rotation with breaks B, 22 fast combined 240 s, 39 disturbed mixed. Models receive the same observations in arrival order. Both have an estimate on every scored instant; neither freezes or discards difficult frames. In the nominal pooled visible condition there are 197,453 held-out optical timestamps. Multiple samples from one recording are correlated. The six recordings share the same collection system.
- **Baseline.** The previous causal trapezoidal integrator aligns each optical observation with its exposure time and propagates angle to the present at the last known gyro rate. This study checks its numerical parity with the original replay on the original motions and with synthetic motion in the tests. The absolute optical reference and noise/delay assumptions are the same as in [the prior replay](../recorded/README.md).
- **Candidate.** Between the last delivered gyro packet and the current time, use the backward difference of the last two measured body-frame angular rates. Clamp its norm, use half its value, extrapolate acceleration for at most 30 ms, then continue at the resulting velocity. For interval t under 30 ms the added rotation vector is 0.5 × gain × acceleration × t². The gain balances lag in smoothly changing motion with overshoot at sudden stops. Optical corrections arrive after 25 ms. Radio delivery is emulated at 10 ms nominal, 25 ms in the stress condition. The common initial bias estimate uses only the first two seconds; all scored windows start afterward.

## Matched p95 orientation errors, degrees

| Condition | Original 6, baseline → candidate | New 6, baseline → candidate |
|---|---:|---:|
| All scored motion, including blackouts | 2.32 → 1.95 | 4.08 → 3.18 |
| Visible | 2.10 → 1.69 | 3.99 → 3.06 |
| Rapid change of angular velocity | 3.13 → 2.49 | 5.25 → 3.97 |
| Direction reversal | 4.17 → 3.19 | 6.51 → 4.77 |
| Beginning of a turn | 2.81 → 2.64 | 3.19 → 2.73 |
| Stop | 1.86 → 1.42 | 4.19 → 3.92 |
| Final 30 ms of a 100 ms gap | 2.96 → 2.46 | 5.93 → 4.90 |
| Final 30 ms of a 300 ms gap | 3.61 → 3.45 | 5.01 → 4.83 |
| Final 30 ms of a 1 s gap | 2.41 → 2.29 | 4.41 → 3.74 |
| Stress, visible | 5.01 → 4.42 | 9.40 → 7.18 |
| Stress, stop | 4.57 → 3.78 | **7.68 → 8.25** |

Visible denotes movement samples outside the imposed blackout with a recent optical fix, excluding times used for optical anchors. Different gap durations sampled different actual movements. The rows cannot be chained into a single time-evolution claim. The adverse stress setup combines a 5° mounting-axis misalignment, residual +1°/s about one body axis, 0.5° standard deviation of optical perturbation per rotation-vector axis, and the slower gyro delivery. Stress results indicate sensitivity to these assumptions. A5 hardware has yet to measure their distribution.

Independent nominal per-recording results give the spread:

| Whole held-out motion | Baseline visible p95 | Candidate visible p95 |
|---|---:|---:|
| Slow rotation | 0.836° | 0.691° |
| Slow rotation with breaks | 0.636° | 0.542° |
| Fast rotation | 7.007° | 5.240° |
| Fast rotation with breaks | 4.640° | 3.435° |
| Fast combined | 1.636° | 1.337° |
| Disturbed mixed | 3.888° | 3.049° |

## Fine adjustment and its cost

A 1 mm chord error across a 50 mm radius is 1.146°. On all visible held-out timestamps the nominal candidate achieved this angular tolerance **79.97%** of the time. Conditional on a recent view and the last delivered gyro reading showing ≤180°/s speed and ≤1,000°/s² acceleration, p95 was **0.546° (0.48 mm)**, 99.63% were within 1 mm, and the maximum was 4.28°. Only **27.32%** of the visible timestamps met that gate. A fine-adjustment cue can exploit this regime; disabling interaction in the other 72.68% would have an obvious usability cost. Gates are a descriptive sensitivity analysis on held-out data. They have not been validated as confidence estimates on new users or on slipped sensors.

At the same sampling rates, changing only the assumed gyro transport delay from 20 to 10 to 5 to 2 ms gave 5.04°, 3.06°, 2.66°, and 2.37° held-out visible p95. These are counterfactual device timings. The A5 five-role preset requests intervals of 15–30 ms and has no confirmed on-body transport distribution. A hypothetical 104 Hz gyro at 10 ms delivery also gave **2.51° visible** on the held-out set. Increasing rate or reducing delay by itself leaves substantial error.

These tests use actual angular motion; they contain no finger-to-object slip, hand-worn sensor adjustments or contact events. Radio and optical delays are modeled, camera fixes during nominal operation are sampled from a high-quality optical system, and the final frame-to-light path is excluded. Both current candidate and baseline integrate continuously during camera gaps, including durations beyond a reasonable interactive clutch timeout. A user interaction can opt to suspend rather than move a part on an unreliable estimate. [Condition and per-recording measurements](results.json) · [Timing and gate sensitivity](envelope.json)

## Reproduce

From this folder, with Python, NumPy and SciPy installed:

```text
python verify.py
python experiment.py
python envelope.py
```

The download uses the pinned BROAD version; SHA-256 input hashes are in results.json. Downloads are cached beside the original study's temporary cache. The verification perturbs every accelerometer-independent gyro packet and optical fix that could not yet have been delivered at chosen cutoffs, including perturbations during a blackout. It checks that earlier predictions stay identical in both nominal and stressed configurations. A second check reproduces the original trapezoid results for those configurations. All scripts complete without connecting a wearable or starting a camera.
