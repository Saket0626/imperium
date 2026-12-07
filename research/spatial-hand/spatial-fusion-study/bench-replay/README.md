# Run the thumb–index desk test on the existing computer

This offline replay joins the Uno foil contact samples with webcam thumb/index markers recorded on the **same computer, same boot, during the same trial**. It runs the actual 32 ms desk grip controller, reports predicted selections and releases, and compares visible turning against the marker on the real knob during a held selection. The camera and pad hardware are accessed only by the two explicitly started recorders. The joiner opens two files and writes a new result. It uses Node 18+ and has no package dependencies.

## Record once and compare

1. Wire the [Uno foil fixture](../pad-bench/README.md). Use the [thumb/index markers](../../spatial-A5/runtime/handlab/five-finger-targets-letter.pdf) and the [marker for the knob](../optical-bench/knob-reference.svg). The thumb marker is ArUco ID 2, the index marker ID 11 and the knob marker ID 37. Use a short separately identified practice run to check the camera can see them. Begin with the pads open.
2. Open two PowerShell windows in the `spatial-fusion-study` folder. Start the two recorders for overlapping periods on the same host. Substitute the port belonging to your Uno and the correct camera index. The recorders require the Python dependencies documented in their own folders. These example commands create new trial files locally.

   ```powershell
   # Window 1
   python pad-bench/log_pad.py --port COM5 --seconds 60 --out pad-01.jsonl
   ```

   ```powershell
   # Window 2
   python optical-bench/record_optics.py --camera 0 --seconds 60 --out optics-01.jsonl
   ```

3. Put the selected knob in the center of the camera view; the default selection circle has radius 46.8 pixels on a 640 × 360 virtual canvas. Perform a real pinch and release, then a brush, a pinch above the knob, a thumb-hidden pinch, a brief contact break during a hold, and a finger slide on a stationary knob. Film independently from a second view, including a distinctive synchronizing sequence at both ends, if you want human-referenced event scores.
4. After both logs finish, run the joiner:

   ```powershell
   node bench-replay/replay.mjs --pad pad-01.jsonl --optics optics-01.jsonl --same-host-session --out result-01.json
   ```

   If the selection region was elsewhere, specify `--target 340,190,45` (x, y, radius in the virtual canvas). This is a fixed task that selects one circular region. Fit target coordinates from a separately observed desk setup before comparing conditions. For a 1280 × 720 camera, (680,380) becomes (340,190). Generally scale equally by min(640/width, 360/height) and center the result. E.g. a 640 × 480 image maps across x=80…560, y=0…360. Images remain unmirrored.

5. By default both markers are required to establish aim. Occlusion may still allow a confirmed release. For a second analysis of the *same logs*, measure where the pads meet relative to each proximal marker and its largest error in calibration trials. If the calibrated mechanism is meaningful in that orientation, use `--allow-single --single-pad-offset 18 --single-uncertainty 19` with measured values substituted. These values express a horizontal offset and error radius in virtual pixels at the 24 px marker scale. The offset points toward the index for the thumb and toward the thumb for the index in the recorded orientation. An uncalibrated assumption can easily make hidden-hand performance look better than it is. Use a new output filename for each configuration. Optional `--camera-age-ms` supplies a separately measured camera-exposure-to-read offset (0 ≤ value < 60); repeat with plausible offsets to see sensitivity.

## How to interpret the result

- `events` gives preview, confirmed grab, release and loss in host milliseconds from the start of overlap. `heldAtOverlapEnd` exposes a hold that outlasted the usable recording. A board reset revokes a held selection. A missing pad stream triggers a 48 ms timeout when the other recorder continues. No release is invented on a boundary. New attempts require observed open pads.
- `coverage` reports optical frames with both, one and neither marker, the fraction of time the controller actually held the target, the usable co-visible reference frames, and rejected pad source-time counts. A low angular error with only a few usable frames deserves little weight.
- `relativePlanarKnobAngle` compares visible thumb-to-index heading change against independent knob-marker heading change during held segments. It zeros on the first co-visible frame and scores subsequent co-visible frames; a gap of over 120 ms or loss of either source resets the segment. Both angles come from the same camera. It can test whether the gesture rotated with the knob. It cannot verify blind rotations, absolute 3D orientation or physically felt display latency. The knob marker never enters the gesture controller. The current desk capture supplies **zero gyro streams**, so the contact controller uses its stable-open release fallback.
- Python's system monotonic clock joins receipt times on the same host/boot. Webcam feature-ready is the delivery time. Image-read-return is a proxy for capture. The camera's exposure time and internal buffering are unknown. For each board segment, the replay maps elapsed board microseconds to host time using the smallest observed receipt-clock offset so far, including the already-arrived samples in the current USB read. A shared USB receipt can therefore deliver several correctly spaced source samples together. The printed pad age is a residual relative to that optimistic mapping. Absolute board/USB transport delay and independent clock drift are unmeasured. The joiner rejects separate-clock/no-overlap recordings and prerecorded-video decode timestamps as the wrong timing basis. The `--same-host-session` declaration relies on you verifying the recordings truly came from the same run. No output here measures motion-to-photon.
- To evaluate correctness independently, annotate a synchronized side video or a separate physical sensor. With `--labels labels.json`, the report scores one outcome per nonoverlapping interval (bounds in milliseconds relative to `timing.originHostMonotonicNs`). Positive cases must acquire and release once within the interval, in order, and after supplied reference edges. Negative cases count any grab. Refuse to interpret offsets as latencies if the independent reference clock cannot be aligned; omit the optional `touchMs` and `releaseMs` and report only interval counts. Video-frame uncertainty and clock residuals belong with any claimed result.

Example label schema (illustrative numbers only):

```json
{
  "clock": "ms_from_overlap_start",
  "reference": "Independent side view aligned by visible start/end sync events",
  "trials": [
    {"id":"pinch-01","startMs":100,"endMs":1500,"intended":true,"touchMs":463,"releaseMs":1228},
    {"id":"brush-01","startMs":1600,"endMs":2400,"intended":false}
  ]
}
```

Run `node --test bench-replay/replay.test.mjs` for the deterministic checks of synchronization, USB batching, geometry normalization, fixtures with/without a reference, scoring and fault behavior. These fixture tests contain no wearer recordings.
