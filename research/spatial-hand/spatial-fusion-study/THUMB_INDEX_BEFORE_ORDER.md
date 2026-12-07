# Thumb and index before ordering parts

[First print instructions](PRINT_THE_FIRST_PAIR.md) include the thumb and index 3MF, the one-page target PDF and the follow-up placement results.

**Decision on December 6, 2026. Hold the custom PCB and full wearable print.** The upgraded thumb–index estimator meets the rotational 1 mm tolerance in some slow, visible cases. Fast motion, slipping fingers, hidden releases and final placement still matter. Use the existing Uno, webcam and a marked knob to identify which of these costs the most accuracy on your own hand. This is an Earth desk experiment. There was no physical VANCE hand trial during this run.

## How much precision is enough?

At a 50 mm radius, 1 mm of edge displacement allows about **1.146°** of angular error. Use `edge error = 2 × radius × sin(angle error / 2)` with the angle in radians. A bigger part is more sensitive to the same angular slip. This conversion describes rotation alone; it excludes translation, depth and visor registration.

| Comparison | Previous | Revised | Meaning |
|---|---:|---:|---|
| Visible hand-turn error, p95 | 3.72° | **2.61°** | Same 480 held-out simulated turns, same 30 Hz camera and 52 Hz gyros. At 50 mm, 3.25 → **2.28 mm**. |
| Early-hidden hand-turn error, p95 | 5.51° | **3.30°** | 4.80 → **2.88 mm**. Last optical fix at most 150 ms old. Full 250 ms blackouts still reached 7.29° p95 with the revision. |
| Visible rigid-body error, p95 | 3.99° | **3.06°** | Six unseen real-motion recordings with modeled webcam/radio delivery. Two slow rotations reached 0.54° and 0.69°; a fast rotation reached 5.24°. The rigid object and the hand simulations have different ground truth. |
| Contact-pad grabs carried through release | 480/672 | **623/672** | Same held-out synthetic attempts. Confirmed-grab p95 fell from 56.10 to **48.54 ms**; provisional preview p95 was **25.15 ms**. |
| Contact-open to confirmed release, p95 | 24.12 ms | **31.80 ms** | On the false-open stress case, checking opening direction with the paired gyros eliminated 89 premature drops out of 96 trials. The additional release delay is the cost of ignoring pad chatter. |

The previous numbers above are from rerunning the old controls on the same held-out patterns as the revision. Motion through a 1 s blackout remained poor, and the worst single simulated hand-turn error increased. In the pad benchmark the revision accepted **0/480** of the original unwanted attempts, then accepted **356/576** in a separate set deliberately containing longer brushes and indistinguishable wrong-depth or wrong-intent grasps. Neither mix estimates a real person's error rate. All pad timings end at the software event. No measured end-to-end result meets the 15 ms motion-to-light stretch target. A 32 ms deliberate closure by design takes at least 32 ms to confirm.

**Complete task.** The revised controller was also tested by making a small 5–7° virtual adjustment and letting go. Direct turning finished **212/576** attempts within 1 mm. A separate **4:1 fine mode finished 377/576** with the same target at four times the hand travel. Its median endpoint error was **0.51 mm** and its p95 **5.19 mm** at a 50 mm radius. A single visible marker can sometimes preserve aim while revealing little about the intended rotation. Selected target, true contact, measured angle, and lasting placement should each be recorded. [Combined trials](coupled-trial/README.md)

## What you can measure on your desk now

1. Connect two scraps of foil as a switch on the Uno. One lead goes to D2, the other to GND on that same board. Keep the pads apart at startup. The alternative wireless layout would put two insulated contacts on the index module; a passive thumb patch would bridge both. This avoids needing an electrical return through the other radio. [Wiring, compiled sketch and logger](pad-bench/README.md)
2. Put the existing thumb and index markers on the digits with removable tape. Attach the independent printed reference marker to a knob or rotating paper dial. Keep its plane facing the camera. Align the physical pointer with a known start angle. Record a steady and a fast turn, abrupt stops, and fingers sliding against the stationary knob. The knob marker is for scoring only. A second camera, protractor reading or encoder can reveal errors shared by the first view. [Optical recorder and printable reference](optical-bench/README.md)
3. Start the pad and camera recorders in separate terminals **on the same computer**. Capture open–pinch–release marks at the start and end. Try at least ten each of ordinary pinches, short brushes, hidden releases and deliberate turns as an initial fault-finding session. Include sustained unintentional contact. Record the intended target and failures; a lost or disconnected input is a separate outcome from release. [Pair and replay the recordings](bench-replay/README.md)
4. Use the paired recordings to find the dominant failure. A stationary knob apparently turning points to finger slip or camera geometry. A distant-looking select with a good pad edge points to ambiguous targeting. Bounce or missed contact points to pad shape or threshold. Large jitter in the shared timing markers points to acquisition or transport. The Uno and camera measure contact and optics; the gyro benefit still needs two synchronized physical IMUs, ideally borrowed or from existing stock.
5. Recheck physical motion-to-light with a camera that sees movement and the display in the same shot. Use the working radius, p95, worst error, missed trials and unintended turns together to decide whether new hardware is justified. A single quiet pose or favorable median is insufficient for the precision claim.

## One-command bench run

With Arduino Uno firmware uploaded and Node.js installed, use Python 3.11 in the study directory. Install the three published packages in the Python environment you intend to use. The check only lists prerequisites and ports. Substitute the port belonging to your Uno in the recording command. It starts the two recorders together, joins the data, and writes a new local report in your user folder.

~~~powershell
python -m pip install pyserial==3.5 opencv-python==4.12.0.88 numpy==2.2.6
python run_thumb_index.py --check
python run_thumb_index.py --port COM5 --camera 0 --seconds 40
~~~

The default replay uses two visible finger markers and the central desk target. Its results describe camera plus contact; adding borrowed gyros requires synchronized angular-rate capture. [Manual recording and optional hand scoring](bench-replay/README.md)

[Recorded motion and prediction limits](recorded-precision/README.md) · [Hand-turn ablations](turn-precision/README.md) · [Contact experiments and adverse cases](pad-precision/README.md) · [Complete pinch, turn and release](coupled-trial/README.md)
