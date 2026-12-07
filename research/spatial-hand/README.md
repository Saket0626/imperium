# VANCE spatial hand hardware and interaction

[First thumb–index print](spatial-fusion-study/PRINT_THE_FIRST_PAIR.md) includes the exact two-piece 3MF, the paper targets and setup instructions for the desk trial.

The [thumb and index pre-order bench](spatial-fusion-study/THUMB_INDEX_BEFORE_ORDER.md) includes the latest accuracy and latency results, foil-contact firmware for the existing Uno, and the camera, scoring and hand-trial instructions.

Start with the [pre-print sensor decision and experiments](spatial-fusion-study/README.md). It covers what happened on real recorded rotation, the best supported sensor count for thumb/index tasks, what failed during simulated grasp and release, and how to reproduce or challenge it. The [physical trial](spatial-fusion-study/PHYSICAL_TRIAL.md) is the next step before committing to five active housings.

## Design history and reference hardware

The original design explored spring-return strings and finger guides. The project moved toward wireless modules to free the finger pads and simplify putting the system on. Camera-only tracking gave a useful low-mass baseline. A single little-finger board established a common electronics design. A5 made that board programmable for any individual finger, with digit-specific optical marks on the same housing. The current question is which fingers benefit enough from active electronics to wear them. The longer-term goal is natural manipulation with a transparent visor. Today's bench interface runs on a desktop.

| Area | Existing A5 evidence and physical limits |
|---|---|
| **Module and electronics** | Shared four-layer **14 × 25 × 1 mm PCB**, nRF52832 radio module and ST LSM6DSOX accelerometer/gyro. The housing carries a distinct camera marker and a timed LED. Default five-role firmware requests **52 Hz**, with a requested Bluetooth interval of **15–30 ms**, subject to host negotiation. The **104 Hz** profile is an index-only bench option. Sensor acquisition rate, actual packet delivery, rendering and screen refresh are separate. [Editable KiCad project and schematics](spatial-A5/electronics/design) · [Sensor profiles](spatial-A5/electronics/firmware/src/sample_profile.h) · [Parts](spatial-A5/electronics/five-role-first/parts-to-order.csv) |
| **Geometry and comfort** | A 76.2 mm right-hand reference, 273 poses and 2,730 pair checks per wearing configuration. Nominal minimum active housing separation **2.563 mm**; minimum across 320 mounting variations **1.008 mm**. The thumb projects **1.053 mm** past its modeled joint plane. Modeled clearance cannot establish freedom from skin pressure or mount slip. [On-hand view](spatial-A5/mechanical/hand-first/views/active-on-hand.png) · [Fit and mounting variations](spatial-A5/mechanical/hand-first/results/contact-and-fit-tolerance.json) · [Reference CAD](spatial-A5/mechanical/hand-first/hand_first.scad) |
| **Optics and workspace** | Dark marker 12 mm, 16 mm including its white border. In rendering tests blur erased all 180 small oblique marker observations at nine pixels of smear. Separate synthetic planar desk registration had p95 0.448 pixels on 450 held-out points. Desk-plane accuracy does not measure fingertip depth or free-space alignment. [Tracking tests](spatial-A5/runtime/handlab/optical-checks.json) · [Desk registration](spatial-A5/runtime/handlab/desk-ar-checks.json) · [Printable targets](spatial-A5/runtime/handlab/five-finger-targets-letter.pdf) |
| **Radio, actions and latency** | Five role-coded firmware images compiled in the preceding project. Synthetic identified radio packets exercised the decoder and browser workcell. Decoded observation to renderer submission was **7.6–8.2 ms p95** across three laptop runs. Camera exposure, real board transport, display scanout and wearer response are excluded. [Packet-to-shaft test](spatial-A5/evidence/packet-to-shaft.json) · [Timing](spatial-A5/evidence/software-timing-repeats.json) |
| **Power and charging** | The housing and board were designed for a removable protected cell. The board has no charge controller or external charging contacts. The existing five-bay concept charges disconnected packs separately. A drop-in charger for five fully assembled devices and battery runtime still require engineering and measurements. |
| **Fabrication status** | The earlier KiCad checks passed on the design. The two enclosure plates are preserved for repeatable comparison. The current recommendation is to measure the two-module and contact options before ordering or printing all five. [Plate archive](spatial-A5/mechanical/hand-first/first-print) · [Plate review](spatial-A5/mechanical/hand-first/results/print-review.json) |

The user’s cost target for an initial system was around US $1,000 with an existing Lenovo V14 G4 IRU, a 144 Hz maximum LG monitor, access to 3D printing, an Uno-compatible board and ESP32. This study required no purchases. Real wear, multi-module radio timing, battery life, end-to-end alignment and visor optics are open. The files here are a hardware research snapshot. The experiments do not change the VANCE application or the existing A5 controls.

## Index

- [What to print and why](spatial-fusion-study/README.md)
- [Grab test and raw results](spatial-fusion-study/grab/README.md)
- [Object-turn comparisons](spatial-fusion-study/turn/README.md)
- [Recorded rigid motion and replay](spatial-fusion-study/recorded/README.md)
- [Hidden fingertip geometry](spatial-fusion-study/handshape/README.md)
- [Next physical trial](spatial-fusion-study/PHYSICAL_TRIAL.md)
