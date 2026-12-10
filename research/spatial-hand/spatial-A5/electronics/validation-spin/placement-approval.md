# JLCPCB placement sign-off · five finished Locate A5 units

**After the [production holds](production-review.md) clear, upload three files from `package/` only:** `Locate-A5-CAM.zip`, `BOM.csv`, `CPL.csv`. Request five identical fabricated and five fully assembled single-up boards. One design, 20 fitted items per board, 100 fitted placements across the order before feeder attrition. J4 is five bare debug contacts. Keep the pack, the mating cable and J4 out of the assembly matcher.

| Quote field | Selection to review |
|---|---|
| Board | FR-4, four copper layers, finished 1.0 mm, 14 × 25 mm outline |
| Assembly | Standard, **Both Sides**, ten placements per face. Vendor-added rails/fiducials. Both historical CAM sessions expanded the carrier to **70 × 71 mm**. Confirm returned carrier and five finished units on the production drawing. |
| Drills | Select **0.20 mm** minimum via hole, actual pads 0.45 mm. Separate NPTH tool 0.90 mm for the two **SW1 locating pegs**. Single-up file stays at 14 × 25 mm. |
| Finish | **ENIG**, 1 µin gold selection. Flatness matters at U4's bottom contacts, U3's hidden lands and J4's pogo contacts. Inspect the plating certificate and stencil preview. |
| Review | Keep automatic placement approval off. Request front, back and production-file previews. Reject C3868041 for C2. Resolve all [three shortages](jlc-live-review.json) covering C2, C5 and U3; archive the returned BOM, annotated placements, PCB/PCBA charges and quote ID before ordering. |

## Check the vendor preview

Use the [two-face drawing](package/placement.svg), [land centers and nets](package/orientation.csv) and [released placements](package/CPL.csv) together. The drawing keeps the antenna edge at the top and reflects X **only for the bottom picture**. The CPL uses a shared coordinate system: origin at an outline corner, X from 0 to 14 mm, Y from 0 to −25 mm. Use the actual Gerber overlay to resolve origin and face. KiCad footprint origins are the exported placement centers; the vendor's library controls its nozzle center and zero angle.

| Face and refs | Orientation to inspect against numbered copper and the actual package |
|---|---|
| Top U1, U6 | Both 0°. Locate pin 1 on the left toward the antenna edge. U1.1 CELL and U6.1 VPRE. Different pad counts. |
| Top U3, U4 | Both 0°. Check the Raytac antenna against the short antenna edge/keepout and its asymmetric pin row. Compare U4's package index mark to the land 1 dot; use ST's top-view reference. |
| Top J1, SW1 | Both −90° (270° modulo 360). For J1, compare the mating opening and anchor tabs, then pins 1 GND and 2 CELL. For SW1, compare the actuator edge, locating pegs and electrical common, pad 2 UV_RUN, pad 1 electrically isolated and pad 3 UV_OK. The bottom J4 dot marks the sense-only VTref end. |
| Top C3/C4/C6, C7 | First three 90°, C7 0°. Nonpolar. Verify size, position and MPN. |
| Bottom U2 | 180°. Pad 1 GND at (8.45, −14.05), pad 2 UV_OK at (8.45, −15.95). Compare package pin 1 and the lone pad against the underside preview. |
| Bottom D1 | 180°. The package cathode belongs on pad 1 GND at (8.25, −20); anode on pad 2 at (6.75, −20). Look from the bottom before approving. |
| Bottom C1/C2/R11 | 180°. These parts are nonpolar. Distinguish C1 0805 from C2 0603. |
| Bottom C5/R1/R3/R6/R7 | 90°. Nonpolar. Keep body and both terminations centered on their lands. |

Stop if the returned view mirrors an entire row, offsets centers or rotates a keyed package. Record any vendor-specific angle correction by reference and retain the corrected preview alongside the release hash. A consistent CAD/CPL and a marked SVG cannot establish JLC's part-specific rotations. The operator signs the actual vendor preview.

Reproduce all land centers, rotations and MPNs by running the [package rebuild](README.md#reproduce-and-decide). Its [output hashes](package/checks.json) identify the exact review files.
