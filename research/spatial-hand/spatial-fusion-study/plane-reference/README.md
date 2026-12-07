# Measure a physical knob turn from an angled webcam

A camera looking obliquely at a circular knob sees an ellipse. A true 45° turn can appear considerably smaller or larger. The existing webcam recorder reported the direction of the printed square in image coordinates. The optional desk-plane measurement recovers millimetre coordinates from a flat reference sheet and estimates the turning square's angle there.

**At a nominal 34° camera tilt, the 95th-percentile error in the measured change of angle fell from 7.17° to 0.75° on the same 115 rendered observations.** At a 50 mm radius these correspond to 6.26 and 0.66 mm at the edge of the physical knob. This improves the reference we use to judge a finger gesture. Freehand placement, contact detection, human intent, and the wearer's motion-to-light latency require their own evidence.

## Set up the desk

1. Print the original [registered US Letter work surface](desk-registration-letter.pdf) at **Actual size / 100%**. Keep the entire page flat, with all four printed squares exposed. Measure the printed 50 mm scale line and verify that one black square measures 32 mm. Tape the paper flat to a rigid surface. A copy of this same page may already be in your A5 collection.
2. Print the [knob target](../optical-bench/knob-reference.svg) at actual size and verify its black square is 30 mm across. Mount it rigidly and centrally on a flat, rotating paper disc or cap between the four reference squares. A pointer and protractor or independent encoder can verify the applied physical angle. The best layout keeps the knob face close to and parallel with the desk sheet. Start close to front-on, light the scene evenly, and include a quiet starting hold. [Finger marker sheet](../../spatial-A5/runtime/handlab/five-finger-targets-letter.pdf)
3. In the study folder, run the combined command below with the port assigned to your programmed Uno. The optional flag adds a separately identified desk-plane result to the optical log from the same camera frames. The original raw measurements remain available for matched comparison. The existing pad replay keeps its original camera-based selection and scoring.
4. Make known turns such as 10°, 30°, and 45° in both directions. Keep the knob fixed while rolling your fingers, then keep the grip steady while turning the knob. On every run examine coverage, rejected frames and mismatch. If the physical knob and the reference square are not rigidly co-rotating, the reference itself has slipped.

```powershell
python run_thumb_index.py --port COM5 --camera 0 --seconds 40 --plane
```

For camera-only measurement or an existing local clip, use either matching command. The output file must be new.

```powershell
python optical-bench/record_optics.py --camera 0 --seconds 40 --out plane-trial.jsonl --plane
python optical-bench/record_optics.py --video recorded-dial.mp4 --out plane-replay.jsonl --plane
```

Each frame's `plane_reference` includes `reference_heading_deg` (knob), `gesture_heading_deg` (projected thumb-to-index vector), the detected anchors, fit error and rejection reason. The knob angle comes exclusively from desk anchors and knob marker 37. Finger estimates use markers 2 and 11. A rejected angle is null. A lost desk fit or knob observation is never carried forward. Read the final `end.plane_reference` section of the optics log for coverage and p95 relative disagreement after the first co-visible frame of each uninterrupted segment. For example, run `Get-Content -LiteralPath .\plane-trial.jsonl -Tail 1 | ConvertFrom-Json | Select-Object -ExpandProperty plane_reference`. A stable zero, independent known turns, and working-point distance are needed for a physical accuracy figure. Unequal finger heights cause parallax in the projected gesture. A matching camera view of fingers and knob does not independently establish shutter-to-display time.

## Reproducible pixel results

The test generates actual ArUco patterns, camera perspective, subpixel phase, sensor noise and specified stresses. The default OpenCV decoder returned corners for both old and new estimators on the same frames. Five seeded camera arrangements and 23 known angles between −67° and +67° gave 115 evaluated views per condition, plus a zero-angle observation for each arrangement. The table compares **paired** angle errors only where both methods returned a usable angle relative to zero. Coverage is listed separately. These are seeded variations of a planar bench fixture, not a population sample or measurements of a worn device.

| Simulated view | Original valid / 115 | Rectified valid / 115 | Matched p95 error, original → rectified |
|---|---:|---:|---:|
| Nearly perpendicular | 115 | 115 | 0.85° → 0.50° |
| Nominal 34° oblique | 115 | 115 | 7.17° → 0.75° |
| Oblique with mild radial distortion | 115 | 115 | 7.76° → 0.68° |
| Oblique with seven-pixel directional blur | 115 | 98 | 8.78° → 1.77° |
| One desk anchor briefly hidden | 115 | 115 | 7.17° → 0.77° |
| Two desk anchors briefly hidden | 115 | 65 | 7.36° → 0.80° |
| 53° steep view | 0 | 111 | Rectified-only p95 0.57° |
| Severe radial distortion | 115 | 0 | Desk fit rejected |
| Knob face tilted 25° relative to the sheet | 88 | 0 | Square-check rejected |
| Bent sheet | 115 | 0 | Desk fit rejected |

Across all 1,380 scored poses the original yielded 1,174 angles, the rectified path 900. On the 789 common poses, p95 fell from 7.41° to 1.02°. The stress-case frequencies are artificial. Strong distortion or a warped page can invalidate the desk map; some smaller geometric errors can pass. Recovery in oblique settings cannot guarantee physical accuracy. Check known angles in the actual camera setup and use a second angle reference when characterizing the remaining error.

## Geometry and verification

The A5 page defines four known squares in millimetres. The estimator fits a homography to the corners of at least three visible, uniquely identified anchors. Convex orientation, area, maximum and RMS image residuals gate the fit. It maps the four knob corners back into desk coordinates, then fits a rotation and uniform scale to a canonical square using all corners. Scale and shape errors flag incompatible viewing geometry. The positive angle is clockwise when looking down at the sheet. A larger raised knob face can trip the size check even when parallel; use a thin target or elevate the sheet until its plane is close to the knob face. No wearer calibration data, continuous angle forecast or opacity estimate was used to fill a missing frame.

Run `python plane-reference/verify_plane.py` with the bench Python environment. It regenerates individual and aggregate results, verifies the old and new CLI modes on the same MJPEG clip and, with Poppler on the path, decodes the actual desk PDF and checks its four marker positions. The artifact hash is checked on every run. The study uses OpenCV and NumPy as already specified for the optical recorder. [Reference implementation](plane_angles.py) · [Aggregate and rejection counts](results.json) · [Individual frames](frames.jsonl)
