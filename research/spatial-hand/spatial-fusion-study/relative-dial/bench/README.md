# Compare a physical thumb–index turn with the optional relative dial

This opt-in bench uses the same camera images, foil contact edges and two mounted A5 boards for both control policies. A separate tag on the knob supplies the planar reference. The **camera-anchored** control also receives gyros. The **adaptive** control can use the two calibrated gyros directly for short strokes and return to the same camera-anchored estimate. Both receive identical gain, target and event timing. This is useful after two working boards are available. The first passive camera-and-foil trial can run today using the [two-log procedure](../../bench-replay/README.md).

## Calibrate once before scoring a run

Record the two distinct 16-hex factory IDs from verified thumb and index boards in your local calibration file. Hold the actual mounts still so the bridge can learn bias. Turn the marked knob about its bench axis in each direction, then perform a deliberate opening with the wrist still. Identify for each board the aligned sensor axis (0, 1 or 2) and sign (+1 or -1). A positive virtual turn should follow the independent marker; the projected index opening rate minus thumb opening rate should increase on opening and largely cancel on common wrist motion. Confirm with held-out motions before the scored trials. Mounts with appreciable cross-axis motion require physical realignment or a validated vector projection before using this axis-aligned reader. A moved mount needs calibration again.

Write this JSON structure locally. The strings for board IDs and the null axes/signs below deliberately require real measurements. Set the desk target using a separate camera view in the unmirrored 640 × 360 working coordinates. Verify the knob tag's positive direction and set referenceSign to +1 or -1. Gain 0.25 is the precision-turn example.

```json
{
  "mountCheck": "Describe the mounting, calibration motions and outcome",
  "target": {"x": 319.5, "y": 179.5, "radius": 46.8},
  "gain": 0.25, "referenceSign": null,
  "thumb": {"chipId": "THUMB_FACTORY_ID", "turn":{"axis":null,"sign":null}, "opening":{"axis":null,"sign":null}},
  "index": {"chipId": "INDEX_FACTORY_ID", "turn":{"axis":null,"sign":null}, "opening":{"axis":null,"sign":null}}
}
```

## Record simultaneously on the same computer and boot

Use the [desk capture instructions](../../bench-replay/README.md) for the camera, printed tags, pad and knob. Explicitly start the existing A5 BLE bridge (`finger_radio.py` in the hardware project's `electronics/five-role-first/`), radio permissions and verified boards. The optional third recorder consumes its loopback `/events` endpoint. It starts no BLE scanning, camera capture, or board firmware operation on its own. Use three terminals in the study directory, with the correct Uno port and camera index:

```powershell
python pad-bench/log_pad.py --port COM5 --seconds 60 --out pad-01.jsonl
python optical-bench/record_optics.py --camera 0 --seconds 60 --out optics-01.jsonl
python relative-dial/bench/capture_radio.py --port 8789 --seconds 60 --out radio-01.jsonl
```

Allow a second of open-pad history before the first turn. Include short and long turns, reversals, a stationary hold with finger slip and a real radio interruption. Keep the independent knob visible even during finger occlusion when possible. Both hand tags are required to acquire the knob. Match the same-host declaration to the physical run; monotonic numbers cannot independently prove the recordings shared a boot. Capture output contains the two hardware IDs and belongs with local trial records.

```powershell
node relative-dial/bench/compare.mjs --pad pad-01.jsonl --optics optics-01.jsonl --radio radio-01.jsonl --calibration mount.json --camera-age-ms 0 --ble-delay-ms 0 --same-host-session --out dial-01.json
```

Both delay arguments are explicit assumptions in milliseconds. Zero is an optimistic sensitivity case. Repeat the replay with plausible or independently measured offsets and a distinct output filename. The bridge exposes bias-corrected angle integrals and age, but no board clock in these messages. The recorder timestamps complete events on the same host clock as the camera. The comparison differences adjacent integrated angles and uses the corresponding estimated sample-time interval. It accounts for published sample age and local SSE transit; USB/BLE transit before the bridge, camera exposure timing and display latency remain approximate or unmeasured.

## Read the comparison

- Check the overlapping milliseconds, total four-millisecond ticks, policy held/responding ticks, losses, per-role admitted samples and each invalidation before reading errors. Full radio-file rejection counters include setup samples outside the common interval. Resets cut ownership. Missed samples cannot form a reconstructed angular interval. With a silent or absent role, optical operation can continue; the report exposes how much relative operation actually occurred.
- The independent knob tag never goes into either controller. Its rotation since the first mutually responding, reference-visible frame of the segment is multiplied by gain, so results are in virtual output degrees. For each subsequent eligible frame, the comparator looks up the most recent 4 ms output tick at or before the assumed exposure. Missing knob tags, gaps over 120 ms, loss of ownership and unusable estimates start a new comparison interval. Report the frame denominators alongside any angular-error claim.
- Compare `onRelativeFramesP95Deg` for the *same* retained frames in each policy. Also read `pairedAbsoluteErrorP95Deg`, `pairedAbsoluteErrorMaxDeg` and coverage for the entire working interval. Null means unscored. The policies can agree on a wrong answer. Independent knob mounting, clock calibration, repeated trials and the unscored failures determine whether the observed result transfers to a human-operated device. The two-log replay accepts independent grab/release time labels when event timing is the question.

## Reproduce the software checks

```powershell
node --test bench-replay/replay.test.mjs relative-dial/bench/compare.test.mjs
python -B relative-dial/bench/test_capture_radio.py
```

These fixtures verify parsing, calibration guards, resets, missing evidence and a temporary localhost event stream. A real two-board recording is needed to establish physical gains.
