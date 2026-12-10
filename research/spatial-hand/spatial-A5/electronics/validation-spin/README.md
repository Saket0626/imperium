# Locate A5 validation spin

**SE-01 source-end revision.** The [separate protection coupon](source-end/README.md) and [pre-ring bench traveler](source-end/bench.md) now define the pack-side assembly, fault fixture and remaining release gates. Ordering the battery-powered ring remains on hold.

**Pack-end reassessment.** The [fault tree, energy bounds and ordering gate](pack-fault-case.md) confirm the ASR00072 PCM and identify the subthreshold lead-fault bypass. Complete the source-end qualification there before ordering.

**Fabrication on hold.** This 30-placement revision is the candidate for a bench qualification. The [power review addendum](power-closure.md) identifies the remaining upstream fault path and unbounded hot-short peak. The [operator procedure](power-bench.md) specifies the six physical comparison groups, trip, startup, reverse polarity, ESD and system tests. Record physical evidence before signing a release.

The rail is now 2.5 V. U1 is TI TPS7A2025PDBVR, U2 is TLV809EA30DBZR, and C1 is Samsung CL21B105KBFNNNE. The protected downstream normal-load allocation is 18 mA including R5. Read the [pin/land register](review/pad-review.csv), [source fingerprints](review/power-sources.json) and [calculated bounds](review/power-bounds.json) together. The earlier LP5907 selection and 20-placement CAM remain available in the [historical record](https://github.com/Saket0626/imperium/tree/97728fa696caa85e4acf3f337b898b1cd8a7187c/research/spatial-hand/spatial-A5/electronics/validation-spin). Earlier assembly STEP models, renders and fit evidence predate the new underside components. Qualify mechanical clearances on the revised article.

## Charge the detached pack off hand

Use a **Neware CT-4008Tn-5V10mA**, one independent Kelvin channel, with a keyed mating lead, fused fixture and separate calibrated voltage, current and temperature measurement. The two-wire ASR00072 carries no temperature signal. Its specified SHR-02V-S-B housing mates with the SM02B-SRSS-TB board header. Fasten an insulated temperature probe to the pouch. Never plug the wearable into the charging fixture or connect the debugger while charging. J1 pin 1 is ground and pin 2 is positive on the board. Meter the mating cable before use.

| Setting | Lab configuration |
|---|---|
| Entry | Protected ASR00072 / 350820, undamaged, measured polarity, 20–25 °C. Accept open-circuit voltage strictly above 3.0 V and below 4.18 V. Reject other states for this trial. |
| Charge | One CCCV step, +8.000 mA, CV 4.180 V at the battery terminals. Cut off at 0.800 mA during CV. No trickle, restart, recovery or float. Disconnect after termination. |
| Independent aborts | Disable output on measured voltage ≥4.195 V, current >9 mA, pouch outside 20–30 °C, charge throughput ≥40 mAh, timeout at 8 h, lost sense lead or measurement. Operator attends the trial. Verify the fault disconnect on a cell emulator first. |
| Accuracy | Cycler spec is ±0.05% of 5 V full scale and ±0.05% stability: 2.5 mV each. Even summing both at setpoint gives 4.185 V before transients. The 10 mA channel's accuracy and stability allowances are 0.005 mA each. Confirm overshoot and cutoff independently, including recovery after power loss. |
| Before a real cell | On a four-wire battery emulator sweep 3.2, 3.7 and 4.18 V, capture CC→CV, cutoffs, lost sense and interruption with an independent interlock. Require Vpeak + uncertainty <4.20 V, Ipeak + uncertainty <9 mA, current falls to zero at stop and stays off after repower. Check actual nameplate, local mains compatibility and valid calibration. |

The pack sheet specifies standard **20 mA**, maximum **40 mA**, maximum **4.20 V**, discharge cutoff **3.0 V** and charging **0–45 °C**. Its IEC report gives 8 mA, 4.2 V and 0.8 mA termination at 20 ±5 °C on the recommended-method page; another table lists 2 mA. The chosen lower voltage deliberately leaves capacity unused. Record which independent limit ended each cycle; an abort invalidates the runtime comparison. This is an external bench procedure with an equipment gate, not a tested charger or measured full-capacity result. [Pack §2](https://files.tinycircuits.com/Datasheets/ASR00072_40mAh.pdf) · [IEC report pp. 5–6](https://files.tinycircuits.com/Datasheets/ASR00072_40mAh_IEC62133.pdf) · [Cycler ranges and modes](https://www.newaretesters.com/Uploads/pro/CT-4008Tn-5V10mA.21.2.pdf)

## Fab and assembly

The [single-up CAM](package/Locate-A5-CAM.zip), [BOM](package/BOM.csv) and [CPL](package/CPL.csv) are a matched set. Specify five finished, fully assembled 14 × 25 mm boards, 1.0 mm FR-4, four layers, with 11 top and 19 bottom placements per board. The native drill files contain 56 plated 0.20 mm drills with 0.45 mm lands, and two 0.90 mm nonplated switch locating holes. Select the 0.20 mm tier, Standard double-sided assembly and ENIG, 1 µin gold, for flat IMU/radio lands and exposed service contacts. The prior vendor configuration required a 70 × 71 mm carrier. Confirm the new production panel drawing, rails, fiducials, part match, stencil and both placement previews. [Placement approval](placement-approval.md) · [Historical JLC observations](jlc-live-review.json)

Exact C2 remains TDK C1608X7R1H105K080AB. Reject the historical 80 pF suggestion. Retain [C2 sourcing attempts](c2-sourcing.json) and verify allocation of every MPN against the new BOM. Historical C5 and U3 shortages and the prior saved quote do not determine current availability. The revised board has no approved vendor quote.

## Reproduce and decide

From this directory run the following commands. The audit independently rebuilds the packet and compares all eight files byte for byte, including the saved and freshly filled copper.

~~~powershell
python audit_release.py 'C:/Program Files/KiCad/10.0/bin/python.exe'
python power_bounds.py
python -m unittest discover -p test_grade_power_capture.py
Get-FileHash package/Locate-A5-CAM.zip,package/BOM.csv,package/CPL.csv
~~~

CAM SHA-256 is `f4b81f20e35b1e8d5b71c824e8ec8001501e50de70bc5dce3ef5aed29f22d9c7`. The [manifest](package/checks.json) identifies individual deliverables, 126 named pin/net entries and 23 declared no-connects. The [arrival traveler](validation-protocol.md) starts with unpowered inspection. [Release evidence](release-evidence.md) · [File register](release-hashes.json)
