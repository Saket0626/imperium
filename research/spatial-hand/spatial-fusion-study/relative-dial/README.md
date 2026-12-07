# Short thumb–index turns between contact edges

For small engineering adjustments, use the finger modules as a relative dial. Once the target and grip have been confirmed from the optical aim and the contact pads, integrate the two calibrated angular rates from the start of that verified contact. Stop at the observed start of the confirmed release. A turn can continue through a short optical interruption. Position and target identity still depend on sight. The feature is an experimental input for short single-axis turns; the existing desk recorder runs its ordinary camera-and-pad path by default.

## Paired comparison before fabrication

The table uses the final 64 new seeds, six intended turn cases and two movement-onset timings for every method. “Within 1 mm” requires one accepted grab, a release, and endpoints within 1.146° at a 50 mm radius. Misses and premature releases count against the total. Several correlated trials use each seed. A simulation seed is not a person. Fine mode asks for four times the hand movement for the same 5–7° adjustment.

| Final comparison, 768 intended turns in each row | Prior within 1 mm | Adaptive relative dial within 1 mm | Prior → new endpoint p95 |
|---|---:|---:|---:|
| Direct mapping, nominal radio | 277 | 596 | 6.76° → 6.39° |
| Fine adjustment, nominal radio | 513 | **652** | 6.35° → **5.53°** |
| Direct mapping, both radios drop for 110 ms after the pinch | 271 | 271 | 6.64° → 6.64° |
| Fine adjustment, same surprise outage | 492 | 492 | 6.37° → 6.37° |

Nominal fine-mode median endpoint error improved from **0.55° to 0.08°**. Responding time inside intended contact decreased from **68% to 63%**. Frozen intervals and failed trials remain in the scoring. A stationary object with fingers rolling against it still produced a p95 unintended peak turn of 3.38° in fine mode. In both policies **120/768** negative cases triggered, all in the sustained-touch challenge; changing how angle is estimated cannot distinguish an intentional pinch from the same observable movement made accidentally. Under an unexpected radio outage the new policy spent less contact time with trustworthy motion than the existing policy (56% vs 68%). The equal endpoint counts do not imply equally smooth motion during the outage. [All conditions and per-case results](results.json)

The same simulator’s original 576 nominal turns reproduced the historical 212/576 direct and 377/576 fine results. The adaptive controller reached 440 and 474 respectively on those inputs. Whole-cohort p95 remained large in several groups. The synthetic improvement depends on measured grip timing, calibrated axes and the assumed finger-to-object coupling and noise. Raw IMU rates in the generator follow the segment rotation closely by construction. Validate magnitude on the actual devices. In 2,328 externally timed windows of real rigid-body movement, the gyro-based release refit had 5.97° p95 against the independent optical reference. Those recordings include larger, faster multi-axis turns and do not include wearers or pads. [Real finite-stroke comparison](rigid-check/README.md)

## Implementation decisions

- [RelativeDial](relative-dial.mjs) uses only already-delivered intervals on a common calibrated time base. Two simultaneous rates are averaged. A single surviving rate can carry a short interval. It holds the valid prefix when both rates become stale, bounds extrapolation to 25 ms and the relative stroke to 300 ms, and suspends integration after a reset or a lasting gap.
- [AdaptiveDial](adaptive-dial.mjs) checks recent packet coverage and age for each digit before granting relative control. It runs the previous camera-anchored angle estimator in parallel. When rates cease, it hands control back to that estimator and removes their offset over 50 ms when visual tracking is available. A working reference reduces the loss caused by a mid-stroke drop. A pure relative-only version scored 0 accurate completions on the final mid-stroke-loss set. The final fallback was assessed on a new seed set after tuning.
- Pads still confirm before acting. The time of the qualified closure starts the incremental calculation even though the first visible response occurs later. The revision changes angle estimation and when motion is accounted for. Radio power, stereo/3D position, real comfort, skin slip and physical motion-to-display latency remain unmeasured.
- Both signed angular-rate axes must be calibrated separately: a turn about the working axis and relative finger opening. The code expects interval-average degrees/second, source/receive milliseconds on the same monotonic clock and a per-device epoch. Numbers for receipt-only timers, unknown gyro axes or substituted zero-rate packets would not be comparable.
- The comparison adds wider target ranges and pre-existing or unexpected link faults. The generator uses the published contact traces, preserves finite camera and radio delivery delays, and includes rolling fingers, held-object slip, dead contact pads and identical false-intent stimuli. The ground-truth event times and model target never enter either controller.

Run `node --test dial.test.mjs` and `node benchmark.mjs` in this directory. The [code and scoring](benchmark.mjs) generate the results, including motion errors over the entire active scoring interval, coverage and uncontrolled stationary turns. [Experimental bench entry point](bench/README.md) · [What to print](../PRINT_THE_FIRST_PAIR.md)
