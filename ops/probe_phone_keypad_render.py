"""Measure authenticated synthetic keypad stops at the Windows render receiver."""

import argparse
from array import array
import json
import math
import os
from pathlib import Path
from threading import Event, Thread
from time import sleep
from typing import Any

from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from owned_process_audio import RATE, clock_ms, measure
from probe_phone_render_stop import MIN_RMS, Receiver, calibration_evidence, render_evidence
from probe_voice_faults import phone
from probe_voice_interruptions import stats
from test_pilot_bandwidth_voice import BandwidthVoiceTests
from vosk import SetLogLevel


class PlaybackMeasurements:
    """Keep an independent digital playback window for each authorized press."""

    def __init__(self, packets):
        self.packets = packets
        self.receiver: Receiver | None = None
        self.started = 0.0
        self.response_at: float | None = None
        self.pre_press_at: float | None = None
        self.stops: list[dict[str, Any]] = []

    def observe(self, kind, payload):
        if kind == "audio" and (self.receiver is None or self.receiver.clear_at is not None):
            self.finish()
            self.started = clock_ms()
            self.response_at = self.pre_press_at = None
            self.receiver = Receiver().__enter__()
        receiver = self.receiver
        assert receiver is not None
        if kind == "before-keypad":
            self.before_press()
        elif kind == "keypad-response":
            self.response_at = clock_ms()
        else:
            receiver.observe(kind, payload)

    def before_press(self):
        deadline = clock_ms() + 280
        while clock_ms() < deadline:
            now = clock_ms()
            recent = [
                at + frames * 1000 / RATE
                for at, frames, _, left, _ in self.packets[-24:]
                if at >= self.started and 0 <= now - at <= 65 and left >= MIN_RMS
            ]
            if len(recent) >= 2:
                self.pre_press_at = max(recent)
                return
            sleep(0.005)
        raise RuntimeError("no recent original signal before keypad POST")

    def finish(self):
        receiver, self.receiver = self.receiver, None
        if receiver is None:
            return
        at = clock_ms()
        receiver.__exit__()
        if receiver.clear_at is None or receiver.onset_at is None:
            return
        packets = [packet for packet in self.packets if self.started <= packet[0] < at]
        rendered = render_evidence(receiver, packets)
        end = max((stamp + frames * 1000 / RATE for stamp, frames, _, _, _ in packets), default=0)
        before = receiver.onset_at - self.pre_press_at if self.pre_press_at is not None else None
        tail = end - receiver.clear_at
        original_after_clear = rendered["last_original_upper_from_clear_ms"]
        silent_tail = tail - max(0, original_after_clear) if original_after_clear is not None else None
        passed = (
            before is not None
            and -10 <= before <= 65
            and rendered["signal_packets"][0] > 0
            and rendered["signal_packets"][1] == 0
            and not rendered["capture_discontinuities"]
            and not rendered["capture_timestamp_errors"]
            and original_after_clear is not None
            and original_after_clear <= 120
            and silent_tail is not None
            and silent_tail >= 150
        )
        self.stops.append(
            rendered
            | {
                "http_response_ms": self.response_at - receiver.onset_at if self.response_at else None,
                "last_signal_before_post_age_ms": before,
                "capture_after_clear_ms": tail,
                "silent_tail_ms": silent_tail,
                "passed": bool(passed),
            }
        )


def repeat(packets, *, model=None, caller=None, keypad_audio=None):
    fixture = BandwidthVoiceTests()
    fixture.setUp()
    device = PlaybackMeasurements(packets)
    try:
        result = fixture.mounted_speech_roundtrip(
            vosk_model=model,
            utterance=caller,
            keypad_stop=True,
            keypad_audio=keypad_audio,
            playback_observer=device.observe,
        )
        sleep(0.32)
    finally:
        try:
            device.finish()
        finally:
            fixture.doCleanups()
    result.pop("keypad_clear_ms", None)
    return result | {"render_stops": device.stops}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tone-runs", choices=(1, 2, 3), type=int, default=3)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a fresh evidence file")
    SetLogLevel(-1)
    ready, stop = Event(), Event()
    audio: dict[str, Any] = {}
    worker = Thread(target=measure, args=(os.getpid(), ready, stop, audio), kwargs={"stereo_levels": True})
    worker.start()
    runs = []
    calibration = {}
    calibrated = False
    try:
        if not ready.wait(8) or "started_ms" not in audio:
            raise RuntimeError(str(audio.get("error", "process-scoped capture did not start")))
        packets = audio["packets"]
        calibration, calibrated = calibration_evidence(packets)
        if not calibrated:
            raise RuntimeError("digital playback calibration did not pass")
        wave = array("h", (int(4100 * math.sin(math.tau * 397 * i / 16000)) for i in range(6 * 16000)))
        tone = phone(wave.tobytes())
        for _ in range(args.tone_runs):
            runs.append(repeat(packets, keypad_audio=tone))
        with WindowsPhoneSynthesizer() as synthesize:
            caller = synthesize(
                {"text": "What time is it?", "voice": {"voice_id": "sapi:Microsoft Zira Desktop"}},
                Cancellation(),
            )
        runs.append(repeat(packets, model=args.model, caller=caller))
    finally:
        stop.set()
        worker.join(8)
        if worker.is_alive() or audio.get("stop_hr") not in (None, 0):
            raise RuntimeError("digital capture failed to exit cleanly")
        stops = [item for row in runs for item in row["render_stops"]]
        measured = [s["last_original_upper_from_caller_ms"] for s in stops if s["passed"]]
        report = {
            "evidence": "signed local keypad callback, real Windows digital output",
            "real_provider_requests": 0,
            "spending_usd": 0,
            "calibration": calibration,
            "calibrated": calibrated,
            "capture_error": audio.get("error"),
            "post_to_last_original_ms": stats(measured) if measured else None,
            "runs": runs,
        }
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, indent=2)
        print(json.dumps(report["post_to_last_original_ms"]))
    if (
        audio.get("error")
        or any(len(run["render_stops"]) != 2 for run in runs)
        or len(stops) != len(measured)
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
