# VANCE spatial workbench

Double-click **Open Spatial Workbench.cmd** in this folder on Windows, or run `python open_workspace.py`. Keep the launcher running during the session. It opens a loopback browser page. All runtime assets are local. Closing the launcher stops the server. [Windows launcher](Open%20Spatial%20Workbench.cmd)

| In the workbench | Try it |
| --- | --- |
| F-22 Raptor | Click an exterior region or point at it with two extended fingers. The view frames the selection and fades the surrounding surfaces. Choose an engine exterior to explore an illustrative fan, blades, wiring and removable display screws in the same scene. |
| Finger module | Inspect 19 exported A2 hardware meshes. Select the cell tray, focus it, isolate it, then use **Fit view** to return. |
| Your OBJ | Bring a virtual assembly onto the screen without a physical part present. Orbit, move, scale, and select named parts. For Blender export, enable **Triangulated Mesh** and preserve object names. File selection reads geometry into browser memory. Materials, textures, engineering units and boundary conditions are outside this importer. [Blender OBJ export](https://docs.blender.org/manual/en/4.4/files/import_export/obj.html) |
| Planetary drive | Set the sun speed, run one second, and scrub the result. Changing the input retires the previous motion. The local Python solver supplies the scene frames and reported speeds. |
| Camera motion | Show either open hand. Pinch thumb and index to use the selected tool. Keep your index extended and pinch thumb to middle finger for a one-hand pan. Open and pinch the other hand to use both together. Camera frames and landmarks stay transient on the device. |
| Compatible AR headset | **Open in AR** appears as an enabled control when the browser reports immersive AR. The scene starts in front of the viewer. A tracked select on a part grabs it. A second tracked select scales around the midpoint. Physical headset acceptance and a secure delivery path for a standalone remote headset remain open. The launcher serves the local machine only. [WebXR session lifecycle](https://developer.mozilla.org/en-US/docs/Web/API/WebXR_Device_API/Lifecycle) |

### Aircraft showcase

The aircraft fills the browser below the camera bar. For the entire display, choose **Controls → Enter full screen**. Select **Start camera** to see a larger mirrored preview directly on the scene. The whole incoming frame maps edge to edge to the viewing area. The dots on the preview show where each hand is aiming. **Controls** also opens the assembly picker and inspection tools.

In a close-up, extend index and middle fingers together and hold over empty space for 0.8 seconds. The ring fills, then takes you back one level. Lower your fingers before repeating. You can also click **Back one level** or **Home**, or hold the same gesture over either button. **Home** returns directly to the entire aircraft.

Back restores the angle, zoom, position and isolation of the parent view you came from. Home resets the view. Place the mouse over a feature before scrolling, or place your hand over it before a five-fingertip zoom. That screen position stays anchored for the gesture. On a touchscreen, drag with one finger to orbit. Use two fingers to slide, pinch or twist. A two-finger gesture never selects a part on release.

The local showcase uses the supplied Blender artwork from `f-22-raptor-fighter-jet-free.zip`. The export retains 40,696 triangles, UVs, corner normals and four 4096-pixel material maps. The viewer groups the exterior by surface for picking. Inside either engine view, the illustrative display insert has its own individually selectable meshes. The display insert is an interaction model with arbitrary dimensions. Its components and wiring do not document the actual aircraft.

Click either engine directly on the jet or click its attached label. The view moves into that engine, with the airframe faded around it. Click a fan blade, a wire or a screw. Click the center hub to reveal the illustrative electric motor, then click a winding or bearing. Each engine has its own parts at a fixed position in the scene. **Back one level** retraces the selection and **Fit view** returns to the aircraft. Hold a display screw for about two-thirds of a second to remove it. **Restore display screw** puts it back on that side.

Start the camera in **Orbit**. A short thumb–index pinch over a part selects it on release. Keep the pinch closed and move to orbit. To pan, touch thumb to middle finger with the index extended. For one-hand zoom, briefly hold all fingertips gathered and open them to enlarge, or start open and gather to shrink. You can reverse directly. With two hands, pinch on both sides and change the distance between them. For fine selection, point with index and middle fingers together, curl the other two and hold the cursor over the part name until the view moves. You can hold a single index pinch on a display screw to remove it.

The source archives and generated aircraft assets stay local. To reproduce on this machine from the repository root, run the following with the local Blender Python environment (Python 3.11, `bpy==4.3.0`, `numpy<2`). Without the artwork the launcher offers the finger module.

```powershell
& .vance/blender-workbench/Scripts/python.exe -B research/engineering-simulation/build_aircraft.py ../f-22-raptor-fighter-jet-free.zip
$env:PYTHONPATH='prototype;ops'
& .venv/Scripts/python.exe -B research/engineering-simulation/check_aircraft.py --output .vance/raptor-showcase
```

### First hands-on test

Run `python hand_trial.py` in this folder for live diagnostics. Select **Start 40-second trial** and follow the five prompts. Keep both hands available for the gestures. **Finish early** stops the camera and saves the session. Once the page confirms the save, you can flag any movements that felt rough.

Use `python hand_trial.py --cycle` for the two-minute version. Once the tracker is ready, eight individual commands appear five seconds apart. The same sequence repeats three times. The page shows the round, command and time remaining, then stops the camera and saves automatically. Optional feedback identifies a movement across the rounds.

Each trial writes a numeric JSONL file under the repository’s ignored `.vance/live-hand/` directory. Run `python review_hand_trial.py PATH_TO_TRACE` to review each phase and any movements flagged afterward. In older trials the reviewer also reports the two seconds before each keyboard mark. Reaching for the key could move the glider. Samples include relative times, handedness confidence, normalized finger gaps and palm positions, recognized grips, and the glider pose submitted for each draw. Camera images and audio stay out of the trace. Result age ends when the browser receives the model output. Draw timing ends at application submission.

During navigation, a high-confidence open-to-firm index closure can acquire on the first closed reading when successive camera frames are 50–150 ms apart. Part selection and looser pinches still need sustained evidence. One-hand orbit uses about 213 degrees per full frame-width sweep.

For two-hand zoom, fine spreads stay proportional up to 40% of the viewport width. Wider spreads increase magnification progressively. If a hand disappears during zoom, the model holds its pose. Bring both hands back into view to resume, opening and pinching again if tracking was lost. To switch to a one-hand turn, visibly open one hand while keeping the other pinched.

Each visible hand has a ring. It narrows as the fingertips approach and fills when the grip engages. With either hand, aim and pinch in **Pick part**, drag in **Orbit** or **Move**, or drag up in **Scale**. A firm pinch can engage after 24 ms of observed contact. Navigation also accepts a slightly looser pinch held for 65 ms after a clear closing movement. A wide opening releases immediately. After a tight pinch, a smaller opening confirmed across successive readings releases the grip. Bring the fingertips together again to re-grab. Camera cadence and hand visibility affect the response.

To use both hands, keep one holding, show the other open, and pinch it. Spread to enlarge, bring your hands together to shrink, slide both to move, or turn them like a steering wheel. These movements can be combined. The assembly transforms around the midpoint of the palms. Let go with just one hand and the other resumes its one-hand tool on its next movement. One partially visible hand at the edge can coexist with the other active grip. A short loss of one tracked hand can resume near its previous position while the other stays visible. One fresh empty frame freezes an existing grip. It can resume at the same nearby palm within 140 ms. Repeated loss, overlapping palms or stale results require reopening. The fixed gestures and their tolerances control the desktop view.

The browser reports processed updates per second, frame age and late samples. The worker processes one image at a time. Capture can reuse a fresh presentation from the last 12 ms when inference completes. The software keeps up to 640 pixels of horizontal input for finger detail. Two hands, quick releases and approximate shapes are covered by the Node tests. The browser replay passes two public hand photographs through the bundled model, mirrors them for a second hand and checks rendered movement, scale and handoff. It reports 60 warm samples per hand count. These measurements end at the browser callback.

Once a grip is established, the workbench matches texture at the fingertips and palm to a newer camera frame as each landmark result arrives. Both hands must match the same frame for a two-hand adjustment. Without a reliable match the view follows the landmarks. A sideways drag with a small, deliberate palm movement starts orbiting. A stationary pinch selects on release. Pointing steadily at one part for 250 ms and at least three readings focuses it.

If a palm leaves view, zoom pauses. To hand off to one-hand turning, visibly open one hand while holding the other pinched. If recognition briefly stalls during navigation, a fresh observation of the same nearby, still-closed grip can resume the drag from its new position. Recovery expires after 700 ms. The reacquisition reading moves nothing and selects nothing. On a slow graphics device the aircraft can temporarily render at lower resolution during a drag. Releasing restores full detail. Camera input, selection geometry and labels retain their resolution.

The photographic replay alternates the direction of one-hand turns and two-hand zooms 16 times each. It measures elapsed time from a changed source image to a WebGL draw with at least 0.055 change in the orientation axis or 4% change in scale. It also counts backward draws during four continuous sweeps in each mode. During an induced landmark stall, the source hands move apart and the rendered glider must hold its scale. Use `--landmarks-only` to exercise the browser without image sampling. Physical camera and monitor latency and hand comfort need a desk test.

To reproduce, download the [open-hand image](https://storage.googleapis.com/mediapipe-assets/right_hands.jpg) and [pinched-hand example](https://github.com/Andromeda1101/Gesticulate/blob/main/asserts/datasets/hagrid_subset_ok_sample.jpg) locally. From the repo root, set `PYTHONPATH` to `prototype;ops` and run `.venv/Scripts/python.exe -B research/engineering-simulation/check_photo_pinch.py --open-photo PATH_TO_OPEN_JPG --pinch-photo PATH_TO_PINCH_JPG --output .vance/pinch-replay`.

![Local OBJ assembly open in the VANCE spatial workbench](evidence/desktop-import.png)

Use your ordinary monitor, seated at normal working distance. Select **F-22 Raptor**, acquire a wing in **Pick part**, turn the model in **Orbit**, and enlarge it in **Scale**. Open your hand, move it away, and verify the model stays put. Repeat with the hand briefly out of view. Report any missed grabs, jumps after release, and the frame-age p50, p95 and late-frame count shown while tracking. Those timings end at the browser callback. Physical motion-to-photon latency needs an external reference. Keep the physical headset and board trials separate.

The Chromium check exercises 19 hardware meshes, six imported glider parts, part isolation, refitting, corrected solver output, and the local MediaPipe worker with a generated video stream. The JS tests exercise fresh pinch, loss and reacquisition using synthetic landmarks, Blender OBJ indices, and headset controller transforms using simulated poses. Human tracking comfort, physical glasses, and full VANCE chat integration remain open. Arbitrary imported meshes currently support inspection. The A5 fixture supports kinematic simulation.

```powershell
& "$env:ProgramFiles/nodejs/node.exe" --test research/engineering-simulation/workspace.test.mjs
$env:PYTHONPATH='prototype;ops'
& .venv/Scripts/python.exe -B research/engineering-simulation/check_workspace.py --output .vance/spatial-screen-check
```

The mesh data, pinch estimator, local vision worker, Three.js 0.180.0 and MediaPipe Tasks Vision 0.10.22-rc.20250304 come from the project's A2 interaction prototype. The A5 gear renderer reuses its checked-in tooth geometry. Dependency licenses are included in `workspace/vendor`. The bundled landmark model is Google's float16 v1. [Hand Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker)

## Offline solver examples

For the A5 assembly, run the model and choose **Pin baseline**. Adjust the sun speed and rerun to see the two sets of signed speeds and their differences. Editing an input clears the current result until a fresh run finishes. In VANCE Studio, the **Compare gear speeds** quick action opens an editable question that uses the same local speed calculation, including in Offline mode.

When reviewing an existing guided two-hand trial, `review_hand_trial.py` now reports three counts during spread and squeeze prompts. These count observations with two accepted index grips, two accepted hands without both grips, and fewer than two accepted hands. Paired with the user's account of the movement, they help distinguish tracking loss from a grip transition.

Run a rigid planetary gear calculation using the A5 tooth geometry, or a small-deflection cantilever calculation using a rectangular beam and a downward tip force. Each run emits the input, its canonical JSON digest, solver schema, assumptions, numerical results and local scene coordinates. Use the CLI below for either model.

From the repo root on the Windows development machine, choose a fresh output filename for each run.

```powershell
$lab = 'research/engineering-simulation'
$python = '.vance/activity-env/Scripts/python.exe'
& $python -B "$lab/solver.py" "$lab/examples/a5-fixed-ring.json" --output .vance/a5-reference.json
& $python -B "$lab/solver.py" "$lab/examples/cantilever.json" --output .vance/beam-reference.json
$env:Path = "$env:ProgramFiles\nodejs;$env:Path"
& $python -B -m unittest discover -s $lab -v
```

The solver uses Python 3.11+ and the beam calculation uses NumPy (tested with 2.4.6). Node runs the parity test against the checked-in A5 JavaScript module. If Node is unavailable that test reports a skip.

| Fixture | Measured software result | What was compared |
| --- | --- | --- |
| A5, 18-tooth sun, 18-tooth planets, 54-tooth fixed ring, sun at 60 rpm | Carrier +15 rpm, planet spin −30 rpm in the stationary frame | Both mesh-rate equations have zero residual. All four angular outputs match the existing A5 pose module at 61 times over one second. |
| Rectangular beam, 500 × 20 × 10 mm, elastic modulus 70 GPa, 1 N tip force | Tip displacement −0.357143 mm | Eight-element stiffness solve versus the closed-form solution. Maximum nodal difference was 4.1 × 10⁻¹⁸ m or less. Tests repeat at 1, 2, 4, 8, 16 and 32 elements. |

The gear model prescribes the sun and ring speeds. Angles are changes from the initial pose and the planet centers lie in the local XY plane. The beam model assumes a perfect clamp, a homogeneous linear elastic material and small displacement. The exact solution here is cubic and is representable by the beam elements. Agreement on this case gives no general mesh-convergence rate. These scene coordinates do not measure physical alignment, gear contact, backlash, strength, real material behavior or headset latency.

## Language-model experiment

```powershell
$env:PYTHONPATH = 'prototype;ops'
& .vance/activity-env/Scripts/python.exe -B research/engineering-simulation/probe_routes.py
```

This exercises Studio's pinned local model on eight synthetic intents twice using disposable state. The model sees the task contract and conversation. The host-side catalog adapter receives a separate, synthetic selected input for that turn. It compares the proposed catalog item, parameter and value with the selection before solving. Missing or mismatched selections request clarification. The grader compares the raw proposal, resolved decision and actual numerical result with the case expectations. Other routes are labels in this experiment. The script emits per-case values and timings and exits nonzero on a resolved mismatch. This development benchmark uses supplied prior turns and has a separate entry point from Studio chat.

The first model-only run matched 14 of 16 proposals. Twice the model supplied zero for the sun speed when only the ring was described as stationary. Those guesses produced no solver result in the baseline evaluator. The adapter preserves an explicit zero and requires a separate selected value before solving. Unit tests also cover a stale speed after a correction, a selection for the wrong tool, malformed proposals and unsupported loads. A future Studio integration must bind the selected value to the current turn, part revision and owner session.

With the same eight cases repeated twice and the same model and prompt digests, 14/16 raw proposals and 16/16 resolved outcomes matched. Six calls reached a solver. Both missing-speed turns returned clarification with no computation. Median model request latency was 1.468 seconds across the 16 requests after readiness. Model startup took 7.203 seconds on this run. These are single-machine CPU measurements. [First run](evidence/model-only.json) · [Independent input check](evidence/selected-input.json)

Twelve engineering unit tests passed with Node parity enabled. Four existing disposable-fixture test modules passed 26 tests in total. Ruff lint and format checks passed. The installed mypy executable could not load its compiled extension under Windows Application Control, so static typing remains unchecked for this increment.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
& .venv/Scripts/python.exe -B -m unittest test_pilot_studio_gmail_inbox test_pilot_studio_lead_followup test_companion_runtime test_pilot_studio_conversation_lanes -q
```
