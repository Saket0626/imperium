"""Measure Windows digital playback during a signed synthetic phone replay."""

import argparse
from array import array
from collections import deque
import ctypes as c
import json
import math
import os
from pathlib import Path
from threading import Event, Thread
import time
from typing import Any
from unittest.mock import patch

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.audio import decode_mulaw
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from owned_process_audio import RATE, WaveFormat, clock_ms, measure
from probe_bandwidth_interruptions import backchannel_continuations, trial, voiced_extent
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases, stats


PHONE_RATE = 8000
PREROLL_SAMPLES = 960
MIN_RMS = 8
REPLACEMENT = "I heard your correction. The next step is to check the new date."


class WaveHeader(c.Structure):
    _fields_ = [
        ("data", c.c_void_p),
        ("length", c.c_uint32),
        ("recorded", c.c_uint32),
        ("user", c.c_size_t),
        ("flags", c.c_uint32),
        ("loops", c.c_uint32),
        ("next", c.c_void_p),
        ("reserved", c.c_size_t),
    ]


class Receiver:
    """Replay each decoded payload once into a bounded, resettable device queue."""

    def __init__(self):
        self.api = c.WinDLL("winmm")
        self.handle = c.c_void_p()
        self.buffers: deque[tuple[WaveHeader, c.Array[c.c_char]]] = deque()
        self.clear_at = self.reset_at = self.onset_at = None
        self.pending_at_clear = None
        self.replacement_at = None
        self.paused_samples = 0
        self.paused = True

    def _call(self, name, *args):
        result = getattr(self.api, "waveOut" + name)(*args)
        if result:
            raise RuntimeError(f"waveOut{name}: {result}")

    def __enter__(self):
        wave = WaveFormat(1, 2, PHONE_RATE, PHONE_RATE * 4, 4, 16, 0)
        self._call("Open", c.byref(self.handle), c.c_uint32(0xFFFFFFFF), c.byref(wave), 0, 0, 0)
        try:
            self._call("Pause", self.handle)
        except BaseException:
            self._call("Close", self.handle)
            raise
        return self

    def _retire_done(self):
        while self.buffers and self.buffers[0][0].flags & 1:
            header, _ = self.buffers[0]
            self._call("UnprepareHeader", self.handle, c.byref(header), c.sizeof(header))
            self.buffers.popleft()

    def _reset(self):
        self._call("Reset", self.handle)
        self._retire_done()
        if self.buffers:
            raise RuntimeError("wave output retained pending buffers after reset")

    def __exit__(self, *_):
        self._reset()
        self._call("Close", self.handle)

    def observe(self, kind, payload):
        if kind == "caller-onset":
            self.onset_at = clock_ms()
        elif kind == "clear":
            if self.clear_at is not None:
                raise ValueError("unexpected second clear in one synthetic trial")
            self.clear_at = clock_ms()
            self._retire_done()
            self.pending_at_clear = len(self.buffers)
            self._reset()
            self.reset_at = clock_ms()
            self._call("Pause", self.handle)
            self.paused, self.paused_samples = True, 0
        elif kind == "audio":
            self._write(payload)

    def _write(self, payload):
        self._retire_done()
        if not 1 <= len(payload) <= 320 or len(self.buffers) >= 24:
            raise ValueError("unexpected payload or playback queue size")
        after_clear = self.clear_at is not None
        # Tag reply identity with stereo sides. Attenuate the test signal locally.
        pcm = array("h")
        for sample in decode_mulaw(payload):
            adjusted = sample // 8
            pcm.extend((0, adjusted) if after_clear else (adjusted, 0))
        data = c.create_string_buffer(pcm.tobytes())
        header = WaveHeader(c.addressof(data), len(pcm) * 2)
        self._call("PrepareHeader", self.handle, c.byref(header), c.sizeof(header))
        try:
            self._call("Write", self.handle, c.byref(header), c.sizeof(header))
        except RuntimeError:
            self._call("UnprepareHeader", self.handle, c.byref(header), c.sizeof(header))
            raise
        self.buffers.append((header, data))
        if self.paused:
            self.paused_samples += len(payload)
            if self.paused_samples >= PREROLL_SAMPLES:
                self._call("Restart", self.handle)
                self.paused = False
        if after_clear and self.replacement_at is None:
            self.replacement_at = clock_ms()


def render_evidence(receiver, packets):
    left = [(at, at + frames * 1000 / RATE) for at, frames, _, before, _ in packets if before >= MIN_RMS]
    right = [at for at, _, _, _, after in packets if after >= MIN_RMS]
    first_old = left[0][0] if left else None
    last_old = left[-1][1] if left else None
    first_new = min(right, default=None)
    old_before_new = last_old is not None and first_new is not None and last_old <= first_new + 10

    def elapsed(at, origin):
        return None if at is None or origin is None else round(at - origin, 3)

    return {
        "signal_packets": [len(left), len(right)],
        "capture_discontinuities": sum(bool(flags & 1) for _, _, flags, _, _ in packets),
        "capture_timestamp_errors": sum(bool(flags & 4) for _, _, flags, _, _ in packets),
        "pending_buffers_at_clear": receiver.pending_at_clear,
        "last_original_upper_from_caller_ms": elapsed(last_old, receiver.onset_at),
        "clear_from_caller_ms": elapsed(receiver.clear_at, receiver.onset_at),
        "reset_from_clear_ms": elapsed(receiver.reset_at, receiver.clear_at),
        "last_original_upper_from_clear_ms": elapsed(last_old, receiver.clear_at),
        "replacement_render_from_first_packet_ms": elapsed(first_new, receiver.replacement_at),
        "original_precedes_replacement": old_before_new,
        "original_render_span_ms": elapsed(last_old, first_old),
        "longest_original_silent_gap_ms": round(
            max((after[0] - before[1] for before, after in zip(left, left[1:])), default=0.0), 3
        ),
    }


def calibrate(packets, *, reset):
    """Prove this capture can distinguish a cleared queue from a draining queue."""
    started = clock_ms()
    pcm = array("h", (int(4500 * math.sin(math.tau * 440 * i / 16000)) for i in range(640)))
    packet = phone(pcm.tobytes())
    with Receiver() as receiver:
        for _ in range(15):
            receiver.observe("audio", packet)
        time.sleep(0.24)
        receiver.observe("caller-onset", None)
        if reset:
            receiver.observe("clear", None)
            for _ in range(8):
                receiver.observe("audio", packet)
        time.sleep(0.65)
        ended = clock_ms()
    return render_evidence(receiver, [p for p in packets if started <= p[0] < ended])


def calibration_evidence(packets):
    drained = calibrate(packets, reset=False)
    cleared = calibrate(packets, reset=True)
    results = {"drained": drained, "cleared": cleared}
    passed = (
        drained["signal_packets"][0] > 0
        and drained["signal_packets"][1] == 0
        and drained["last_original_upper_from_caller_ms"] >= 200
        and cleared["original_precedes_replacement"]
        and cleared["pending_buffers_at_clear"] > 0
        and cleared["last_original_upper_from_clear_ms"] <= 100
        and all(
            not row["capture_timestamp_errors"] and not row["capture_discontinuities"]
            for row in results.values()
        )
    )
    return results, passed


def exercise(model, synthesize, opening, case, stimulus, packets, *, jitter):
    started = clock_ms()
    after_backchannel = case["case"].startswith("backchannel-then-")
    with Receiver() as receiver:
        outcome = trial(
            model,
            synthesize,
            opening,
            case,
            stimulus,
            during_render=after_backchannel,
            playback_lead_packets=0 if after_backchannel else 15,
            playback_observer=receiver.observe,
            finish_reply=True,
            replacement_reply=REPLACEMENT,
            jitter=jitter,
        )
        time.sleep(0.35)
        ended = clock_ms()
    evidence = render_evidence(receiver, [packet for packet in packets if started <= packet[0] < ended])
    expected = case["expected_interrupt"]
    verdict = (
        outcome["reply_boundary"] == ("cleared-after-submission" if expected else "original-reply-complete")
        and outcome["owner_turns"] == 1 + int(expected)
        and evidence["signal_packets"][0] > 0
        and not evidence["capture_timestamp_errors"]
        and not evidence["capture_discontinuities"]
    )
    if expected:
        verdict = (
            verdict
            and evidence["original_precedes_replacement"]
            and evidence["clear_from_caller_ms"] is not None
            and evidence["clear_from_caller_ms"] >= 0
            and evidence["last_original_upper_from_clear_ms"] <= 100
            and evidence["replacement_render_from_first_packet_ms"] >= 0
        )
    else:
        verdict = verdict and evidence["signal_packets"][1] == 0
    return outcome | evidence | {"passed": bool(verdict), "jitter": jitter}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--repeats", choices=range(1, 4), type=int, default=1)
    parser.add_argument(
        "--compare-play-packets", action="store_true", help="Test 20 ms output packets against 40 ms"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output file to preserve previous evidence")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    cases = {row["case"]: (row, phone(data)) for row, data in load_cases(args.waveforms)}
    ready, stop = Event(), Event()
    capture: dict[str, Any] = {}
    worker = Thread(target=measure, args=(os.getpid(), ready, stop, capture), kwargs={"stereo_levels": True})
    worker.start()
    rows = []
    calibration = {}
    calibrated = False
    try:
        if not ready.wait(8) or "started_ms" not in capture:
            raise RuntimeError(str(capture.get("error", "process-scoped capture did not start")))
        calibration, calibrated = calibration_evidence(capture["packets"])
        if not calibrated:
            raise RuntimeError("digital render capture did not distinguish queue reset from drain")
        with WindowsPhoneSynthesizer() as synthesize:
            synthesize.prepare()
            opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
            correction = synthesize(
                {
                    "text": "Actually, Friday this week, same time.",
                    "voice": {"voice_id": "sapi:Microsoft Zira Desktop"},
                },
                Cancellation(),
            )
            selected = [
                (row | {"resume_byte": voiced_extent(data)[0]}, data)
                for row, data in (
                    cases[name] for name in ("correction", "quiet", "backchannel", "continuous-noise")
                )
            ]
            selected.extend(backchannel_continuations(cases["backchannel"][1], correction, (600,)))
            default_ms = bandwidth_speech_host._PLAY_CHUNK * 1000 // PHONE_RATE
            packet_sizes = (40, 20) if args.compare_play_packets else (default_ms,)
            for repeat in range(args.repeats):
                ordered_sizes = packet_sizes[::-1] if repeat % 2 else packet_sizes
                for case, data in selected:
                    for packet_ms in ordered_sizes:
                        with patch.object(
                            bandwidth_speech_host, "_PLAY_CHUNK", packet_ms * PHONE_RATE // 1000
                        ):
                            row = exercise(
                                model,
                                synthesize,
                                opening,
                                case,
                                data,
                                capture["packets"],
                                jitter=bool(repeat % 2),
                            )
                        rows.append(row | {"play_packet_ms": packet_ms, "repeat": repeat + 1})
    finally:
        stop.set()
        worker.join(8)
        if worker.is_alive():
            raise RuntimeError("capture worker did not exit")
        report = {
            "evidence": "signed synthetic phone loopback and process-scoped Windows digital render",
            "acoustic_output_measured": False,
            "preroll_ms": PREROLL_SAMPLES * 1000 / PHONE_RATE,
            "capture_error": capture.get("error"),
            "capture_stop_hresult": capture.get("stop_hr"),
            "calibration": calibration,
            "calibration_passed": calibrated,
            "spending_usd": 0,
            "live_requests": 0,
            "trials": rows,
        }
        for name in (
            "last_original_upper_from_caller_ms",
            "clear_from_caller_ms",
            "last_original_upper_from_clear_ms",
        ):
            values = [row[name] for row in rows if row["passed"] and row["expected_interrupt"]]
            report[name] = stats(values) if values else None
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, indent=2)
    if capture.get("error") or capture.get("stop_hr") != 0 or not all(row["passed"] for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
