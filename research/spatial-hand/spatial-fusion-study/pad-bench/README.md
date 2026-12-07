# Thumb–index foil test with an existing Elegoo Uno

Start here to see whether a physical contact cue survives a light pinch, thumb sliding, repeated use, and short brushes. The fixture streams one raw switch bit. It can be made with an Uno R3-compatible ATmega328P, its USB cable, two spare jumpers, scraps of aluminium foil, and tape if already on hand. The first test uses no custom board, battery, conductive glove or 3D-printed part. Physical results depend on the actual contact surface and the way the wires pull on the fingers.

## Fastest wiring

Unplug USB while attaching or moving the jumpers. Run digital pin **D2** to a small foil patch taped over an insulating backing on the thumb, and **GND** to a similar patch on the index. Keep the foil exposed only on the contacting side and wrap/sandwich the jumper metal in foil at its covered end. Route the two leads loosely along the back of the hand, leave room at the joints, and tape the leads to the desk-side cable for strain relief. An initial test using two foil scraps held on cardboard checks continuity before taping anything on the hand. Use the USB-powered Uno alone; the sensing path goes only between D2 and ground.

```text
Inside Uno                    Thumb             Index             Same Uno
internal pull-up → D2 ─────── foil A      ↔     foil B ─────────── GND
                                    actual pad touch
```

The input defaults HIGH and reads LOW when the foil surfaces touch. The sketch converts LOW to pressed=1. Its onboard L LED follows the sampled raw switch. Dry skin need not conduct. Dirty or creased foil can cause missed touches or chatter. With the device powered, hold the pads apart first (LED off), then touch the foil faces together and hold (LED on). If the LED stays in either state when it should change, inspect the leads before testing software.

## Same-finger electronics for a later wireless design

Separate finger modules powered by separate batteries cannot close this circuit by attaching a single electrode to each. Put **both** terminals of the switch on one module instead. For the first desk test, tape two foil strips side-by-side on the index with a narrow insulating gap; one strip goes to D2, the other to the same Uno's GND. Put a single unwired, broad conductive patch on the thumb. The thumb patch bridges both index strips during a pinch. It can also bridge two interleaved comb-shaped traces on a purpose-made flex circuit later. Compare simple strips with alternating traces, testing off-centre touch and pad shear. A mirrored arrangement on the thumb also works. This topology can use one radio because the thumb bridge is passive. Check that the two index strips never short through folds or sweat; log shorts and misses separately.

```text
Index pad →    D2 teeth   ┃ ┃ ┃      same board, two isolated conductors
              GND teeth   ┃ ┃ ┃      interleaved with D2 across small gaps
Thumb pad →   [passive foil bridging a D2 contact and a GND contact]
```

These are alternative connections to the **same** sketch and logger. The UNO stage has leads; it evaluates contact quality before committing to wearable packaging. The existing A5 PCB needs a verified spare input and physical return/connector route before this can become a wearable module.

## Load and record on Windows

1. Open [foil_contact.ino](foil_contact/foil_contact.ino) in the Arduino IDE. Select **Arduino Uno** and the USB port belonging to the board. Upload only to that selected board. Close the IDE Serial Monitor before using the logger.
2. In this folder, run the following. Replace COM5 with the port printed for your Uno. Each trial needs a fresh filename. The example records 60 seconds.

   ```powershell
   python -m pip install pyserial==3.5
   python -m serial.tools.list_ports
   python log_pad.py --port COM5 --seconds 60 --out thumb-index-01.jsonl
   ```
3. Start with pads open and give the board time to restart after opening the serial connection. In view of an independent camera make a distinctive sequence of short, long and short pinches at the start and end of the trial so board time and video time can be aligned and drift checked. Keep the known reference knob or independent target and a display response patch in that camera's view. A known encoder on the knob can supply object angle.
4. Test actual press, release, sliding without release, light brush, an accidental prolonged press, a pinch in the air, a switch stuck closed, and a thumb hidden from the *production* webcam. Keep a stationary knob still while changing finger positions. Log thumb sliding on one pad without bridging both electrodes. Keep the independent side camera or reference switch visible when the production camera is hidden.
5. Compare grip onset/offset in independent video or a separate reference switch with the candidate pad and command. The Uno's own LED and switch share a signal, so their agreement verifies sampling/delivery only. A 240 fps video resolves frames about 4.17 ms apart. The fixture samples every 8 ms and can miss shorter taps. USB receive time measures buffered host arrival. An unfilmed raw edge cannot establish physical hand-to-screen latency. For a reference wired into a separate board, record common synchronization edges or visible LEDs at both ends.

## Files, protocol and faults

- [Sketch](foil_contact/foil_contact.ino) polls at 125 Hz without waiting to debounce. Where a time slot is missed or the UART lacks space it counts the skipped slot or dropped sample. It transmits the boot header `B,1,125` and samples `S,seq,board_us,pressed,skipped_slots_total,dropped_tx_total` at 115200 baud. Source timestamps are from the Uno's micros() clock. A genuine sample retains raw state, including bounce, so later algorithms can be compared on identical evidence.
- [Logger](log_pad.py) writes a new JSONL file exclusively. It records raw board and per-segment elapsed times, sample sequence, relative host arrival (host_rx_ns) and absolute host monotonic receipt (host_monotonic_ns, Python time.monotonic_ns on the recording machine), counters, boot, malformed lines, duplicates/resets, gaps and capture end. It handles 32-bit counter wrap while sampling regularly. A silence of over 100 ms is marked when detected by the serial read timeout; a USB exception ends the run. Use the absolute host clock to pair records with optical receipts on the same machine. The board clock is separate and the USB one-way delay is unknown; measure it before interpreting precise timing. A new connection starts a new file. A boundary carries no switch state; rearm on an observed open after a boundary before using the stream to commit a new grab. A stopped or disconnected stream cannot count as a release.
- To repeat four logger checks, run `python verify.py`. They cover wrap, gaps, duplicate and reset, short reads, malformed data, silence, and overwrite protection. These tests use a protocol fixture.
- **Build check.** The sketch compiled for `arduino:avr:uno` using Arduino CLI 1.6.0 and AVR core 1.8.6. It uses 4,032 of 32,256 bytes of program storage and 226 of 2,048 bytes of static RAM on that build. Four unused-parameter warnings came from the AVR core's new.cpp. The firmware was neither flashed nor worn during the build check. [Arduino CLI release](https://github.com/arduino/arduino-cli/releases/tag/v1.6.0) · [Arduino digital pull-up example](https://docs.arduino.cc/built-in-examples/digital/InputPullupSerial/)
