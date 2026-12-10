# Alive v0 â€¢ Locate-controlled secondary display

Open **Alive display** in the spatial workbench. The laptop renders the existing planetary gearbox to a black 1920 Ã— 1080 canvas. The Air 2 is the extended DisplayPort monitor. The v0 camera is head-locked. There is no pose tracker in this path. The camera update is separate from geometry and ring control so an anchored-camera experiment can reuse both.

## Run the physical demo

From the repository root on Windows, use a USB-C port and cable supporting DisplayPort video. Connect the glasses, select **Extend** in Windows and confirm the Air 2 display is actually receiving 1920 Ã— 1080. Select the measured refresh mode and record it. Start the previously qualified little-finger board **only after its [arrival checks](../../spatial-hand/spatial-A5/electronics/validation-spin/validation-protocol.md)**. In separate terminals run:

~~~powershell
& "$env:LOCALAPPDATA/VanceFingerRadio/venv/Scripts/python.exe" research/spatial-hand/spatial-A5/electronics/five-role-first/finger_radio.py --roles little
python research/engineering-simulation/open_workspace.py
~~~

Use a Python environment with the bridge's pinned `requirements.txt` if the local BLE environment is absent. In Alive, choose the connected display with **Find displays â†’ Present**, or move that window to the extended display and select **Present**. Keep the board still until the bridge has identified its role and calibrated bias. Select **Engage ring**, or press Space in full screen. Rotate the module about its marked Z axis to rotate the assembly. Press Space to release, Esc to exit. Swapping devices, losing identity, a stale sample or an integration break requires re-engagement. Pinning a factory identity during a bridge session is a bench check, not BLE authentication.

## What qualifies as a physical pass

1. Photograph the host layout and both display outputs with a test operator present. Require a visible, legible gearbox through the glasses with the laptop remaining usable. Rotate the head while the board is stationary. The overlay must stay fixed in display coordinates. Record the negotiated desktop timing, scaling, cable, host GPU/driver, board and firmware hash.
2. Mark the ring and rigid jig, record 30 separated signed turns per direction at each slow/fast condition, then hold the jig still. Check sign and motion on the actual glasses. Release the clutch, disconnect the board, reconnect, and test tab hide/show. Require zero unintended changes while released or disconnected and no motion on reconnect until deliberately engaged. Repeat with a second board claiming the role if available.
3. For motion-to-pixels, frame the physical pointer and a **through-lens view of a moving CAD edge** in one fixed camera shot at verified constant â‰¥240 fps. Lock exposure/focus, verify actual cadence and rolling-shutter timing against a flashing reference visible in both regions. Place both regions on the same sensor row if possible. Reject dropped/duplicated frames or unbounded row delay. Keep pre-roll. Record first visible pointer movement and first direction-consistent change to that CAD edge for each trial. A host screenshot, the BLE callback, and the 5Â° screen witness alone cannot measure this interval.
4. Save the original clip and blinded annotations with columns `clip_sha256,condition,trial,first_motion_frame,first_pixel_frame`; use a blank pixel frame for a miss. Verify frame bounds against the video and independently review ambiguous onsets. Run `python research/engineering-simulation/alive/score_optics.py annotations.csv capture.mp4 --fps 240` with the actual verified rate. Keep capture SHA, annotation SHA, fps, p50/p95/worst and misses by condition. Proposed screening threshold is â‰¥30 scored, zero misses, p95 plus one frame â‰¤85 ms **per condition**. Add any measured residual system uncertainty before accepting. Keep the project's 15 ms stretch target separately. Log failure rather than pruning long trials.
5. Tag the result as real glasses only when both the optical recording and the identity-checked bench stream belong to the same run. [Board motion/fit gates](../../spatial-hand/spatial-A5/electronics/validation-spin/validation-protocol.md)

## Reproduce the software evidence

From repo root, the browser test launches a disposable Chromium profile and binds its fixture to a separate ephemeral loopback port. The operator's real bridge uses port 8789.

~~~powershell
$env:PYTHONPATH='ops;prototype;research/engineering-simulation'
.\.venv\Scripts\python research/engineering-simulation/alive/check_display.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output "$env:TEMP/alive-check"
node --test research/engineering-simulation/alive/control.test.mjs research/engineering-simulation/workspace.test.mjs
python -m unittest discover -s research/spatial-hand/spatial-A5/electronics/five-role-first
~~~

The [browser record](evidence/browser.json) and its two crops show the real compositor responding to fixture input through the workbench relay. The original [blocked import](evidence/discovery.txt) and [12-second retry](evidence/discovery-retry.txt) are preserved byte-for-byte. Repeat the bridge command above with `--roles little index --observe-seconds 12`. The old bridge UUID is per process; compare adapter state, identity and accepted counts. The retry reached Scanning with zero accepted samples. [Display inventory](evidence/display-host.json) is reproduced with `Get-PnpDevice -PresentOnly -Class Monitor` and `Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Screen]::AllScreens`. The observed host had one integrated display. Ring-to-glasses latency remains unmeasured.

## Alive v1 architecture decision

The [KiCad draft](v1/alive-v1.kicad_sch) uses numbered Frame package balls where the source identifies them. Its A1 IF labels are **logical interface positions**. All components are excluded from assembly; symbols expose only the reviewed subset. This is a separately powered, off-hand display-board study. Keep it out of the Locate manufacturing upload.

| Frame reference | Alive choice and engineering reason |
|---|---|
| nRF52840-CKAA control, SWD, MCU-to-FPGA SPI | Retain the control/configuration path and sense-only debug interface. Render the full 1080p v0 scene on the laptop. BLE control messages and local FPGA graphics do not provide a DisplayPort video receiver. Host pixel transport for v1 remains undecided. |
| LIFCL-17-7UWG72C FPGA | Retain configuration clock, COPI/CIPO, chip select and PROGRAM; keep scanout separate from control firmware. The rev-7 drawing and HDL expose Y[3:0], Cb[2:0] and Cr[2:0]. The hardware manual describes 4+2+2. The draft follows the drawing for the ten signals and leaves the adapter-to-panel mapping open. |
| Display connector and scanout | Target the ECX336C class, 640 Ã— 400, with separate logic and analog domains. The distributor lists 1.8 V logic, 10 V analog and RGB/YCbCr interfaces. Neither pin compatibility with Frame's FPC nor suitability of Frame's clock, bit alignment, start sequence or optical engine has been established. Obtain the exact revision, connector drawing and vendor timing/init tables before assigning FPC lands. |
| MAX77654B SIMO PMIC and boost | Carry over the documented control bus and a subset of the SIMO power path. Core and auxiliary rails, inductor and bootstrap are identified on the draft. J3 reserves a separately limited lab analog supply for panel characterization. Hold it off until rail order and backfeed are verified. The omitted regulator passives, bank supplies, sequencing, oscillator, RF layout and decoupling preclude fabrication. |
| Battery, charger, camera, mic and IMU | Frame documents typical operating current of 80 mA and a two-cell 210 mAh system. Locate's ASR00072 permits 40 mA maximum discharge. Keep Locate's cell and charger electrically independent, use a bench simulator for the display draft, and leave camera/audio/head tracking out of the v0 demonstration. No parallel connection or assumed glasses battery budget. |

Reproduce the draft with `python research/engineering-simulation/alive/v1/draft.py`, then run KiCad 10.0.6 `sch erc --severity-all --exit-code-violations` and `sch export netlist --format kicadxml` against `v1/alive-v1.kicad_sch`. The adjacent project and symbol table are required. A clean ERC on passive interface symbols checks connectivity and library resolution; full part ERC, display timing, optical safety, current and thermal behavior remain open. The Frame source drawing credits Brilliant Labs under CERN-OHL-P v2. See the source license and notices before reusing its original design files. [Pinned source hashes](sources.json) Â· [Frame schematic](https://raw.githubusercontent.com/brilliantlabsAR/docs/9b35c95543a604d65ed41d0ea7b50729946b7af9/frame/frame-schematics.pdf) Â· [Frame firmware and gateware](https://github.com/brilliantlabsAR/frame-codebase/tree/d3096344a8135385b5f1f4c92962d55e5c77d8d2) Â· [ECX336C distributor specification](https://www.restarframos.com/product/image-sensors-vision-components/microdisplays/sony-ecx336c/)
