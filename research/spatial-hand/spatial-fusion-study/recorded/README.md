# Real-motion replay for rotation

A gyroscope on the segment being turned reduced orientation error between optical updates and during brief dropouts. Across six recorded motions, the 95th-percentile orientation error with a visible target fell from **8.96°** with a camera velocity predictor to **2.10°** with timestamped optical corrections and gyro integration. This is a test of one rotating rigid body. It leaves finger contacts, skin slip, task completion and object rotation during a changing grip open.

## What was measured

BROAD supplies physical angular velocity from an inertial unit and orientation from an aligned eight-camera OptiTrack system. The recordings include slow and fast multidirectional rotations, rotations with breaks, and two trials with translation as well as rotation. We used trials 01, 04, 06, 08, 19 and 21. Their author-designated movement periods total 826.83 seconds. Both modalities were provided by the authors on a common 285.714 Hz time base. D. Laidig, M. Caruso, A. Cereatti and T. Seel published the data under CC BY 4.0 in 2021. This analysis subsamples, delays and masks their measurements. [Paper](https://doi.org/10.3390/data6070072) · [Data at the exact revision](https://github.com/dlaidig/broad/tree/7e2f8189bb4a3ac91eae32c69b6bc87f08a6e2ad) · [License](https://creativecommons.org/licenses/by/4.0/)

The simulated camera samples orientations from that optical reference, withholds them for 25 ms and skips selected exposures. Its corrections are unusually clean in the nominal replay. A real webcam has image-specific orientation errors, occasional wrong identities, exposure blur and variable processing time. The reference at the other timestamps is from the same optical tracking system. The gyro stream is an independent, physical measurement. There was no new camera recording, five-finger trial, radio measurement, contact trial or display latency measurement in this replay.

## Results

Values are pooled 95th-percentile absolute 3D orientation errors in degrees. The sample count is the number of held-out optical timestamps. Successive samples of one motion are correlated. Per-trial results and medians are in [recorded_results.json](recorded_results.json).

| Scored condition | Samples | Latest camera pose | Camera velocity predictor | Gyro, held-rate integration | Gyro, trapezoidal integration |
|---|---:|---:|---:|---:|---:|
| Visible target | 183,794 | 23.97 | 8.96 | 3.35 | 2.10 |
| Visible, rapid angular-velocity change | 63,077 | 30.28 | 13.40 | 4.94 | 3.13 |
| Visible, beginning a turn | 167 | 20.00 | 14.88 | 5.43 | 2.81 |
| Visible, coming to a stop | 114 | 6.40 | 11.50 | 3.86 | 1.86 |
| Final 30 ms of 100 ms dropout | 505 | 71.18 | 30.56 | 6.31 | 2.96 |
| Final 30 ms of 300 ms dropout | 521 | 145.04 | 103.93 | 10.46 | 3.61 |
| Final 30 ms of 1 s dropout | 512 | 156.81 | 167.42 | 7.60 | 2.42 |

The six visible trial-level p95 values with trapezoidal fusion span 0.75° to 3.77°. It improved on the camera predictor in every trial. The 1 s gaps sampled different motions from the 300 ms gaps. Their tail errors cannot describe how one continuing movement evolves over time. The 120 ms cap on camera extrapolation avoids indefinitely inventing motion. By a 1 s gap, that estimator has been holding for most of the gap. It can overshoot when the real board stops.

With an additional 5° mount-axis error, +1°/s residual gyro bias, independent 0.5° standard-deviation optical error per rotation-vector axis, and gyro delivery extended to 25 ms, trapezoidal-fusion p95 rose to **5.02° visible** and **8.89° at the 300 ms gap**. These perturbations are sensitivity assumptions. With original nominal assumptions, a 60 Hz camera with the same 25 ms processing delay produced 2.02° fused p95 when visible, while a 104 Hz gyro with the camera left at 30 Hz produced 1.57°. Sampling faster could require a new radio packet scheme, and doubling the rate could change power and delivery time. The original latency assumptions were held fixed to expose the sampling effect.

## Replay details

- Nominal webcam rate 30 Hz, exposure-to-estimate delay 25 ms. Radio-delivered gyroscope 52 Hz, 10 ms delay. Samples at each emulated sensor tick use the latest available native sample time. No real A5 sensor filtering, saturation, packet jitter, or display scanout is modeled.
- The dataset supplies scalar-first unit quaternions from the rigid body to the world (ENU). Angular rates are body-frame rad/s. The replay estimates bias using only the initial two seconds in each recording. The maximum initial recorded angular speed across these trials was 0.92°/s. Published alignment is treated as calibrated. Real modules need repeatable finger/bone-to-sensor alignment or independent calibration.
- Both optical estimators receive identical anchors. Velocity prediction uses the body-frame difference between the latest two delivered exposures, extrapolates for up to 120 ms and clears velocity after an inter-anchor gap over 105 ms. The 120 ms cap is fixed across every trial. A differently tuned camera-only predictor could change the comparison.
- Fusion anchors at the optical **exposure** time, then replays body-frame gyro increments up to the time of the requested estimate. Trapezoidal integration uses both ends of a gyro interval only after the second reading has arrived. From the newest delivered gyro sample to the present, it extrapolates using that last rate. There is no lookahead into the missing optical interval.
- Optical corrections are fully weighted each time; snap/jitter and orientation offset during reacquisition would need separate evaluation on hand hardware. Comparing the simple lower-order integral with the trapezoidal one exposes a sizeable software-only improvement at an identical rate.
- Blackouts repeat from one second into every four-second cycle, cycling through 0.10, 0.30 and 1.00 seconds independently of motion. The score aligns gap time to when the lost exposure would have been delivered. The last 30 ms of each gap are scored. Missing source optical data and all scheduled optical anchor timestamps are excluded from scoring. The visible group requires a valid anchor no more than the optical delay plus 40 ms old.
- A rapid change means the magnitude of the physical gyro velocity-vector difference over 100 ms exceeds 90°/s. Turn starts have speed below 20°/s 100 ms earlier and above 80°/s now. Stops reverse those thresholds. The measured gyro is used only to label these subsets within the evaluation. The estimator receives no event labels.
- Orientation error is the shortest quaternion angle, `2 acos(abs(dot(q_est,q_reference)))`, converted to degrees. The published original common-time optical reference can contain temporally interpolated values. Withholding timestamps avoids evaluating an input at the same instant; it does not create a separate optical ground-truth instrument. No degree value here describes fingertip displacement, human perception, or motion-to-photon latency.

## Reproduce

Run in this folder with Python 3.11, NumPy and SciPy. The verified run used NumPy 2.4.6 and SciPy 1.17.1.

```powershell
python .\replay_broad.py
python .\verify_replay.py
```

The replay fetches six .mat files from a pinned public Git revision into the system temporary directory on first use. Use `--cache` to supply an existing download or specify a persistent directory. The results file records each original SHA-256 hash, trial-level and pooled data, scored sample counts, and calibration metadata. The verifier checks quaternion signs and angles against a known constant rotation, multidirectional motion, and exact invariance of scored past estimates when all future inertial and optical data are perturbed. Both checks and the full replay passed on the authoring system.
